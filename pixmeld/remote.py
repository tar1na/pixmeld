"""Fetch bounded HTTPS assets, validating and pinning the actual peer."""

import ipaddress
import os
import socket
import subprocess
import sys
import time
from urllib.parse import urljoin, urlsplit

import certifi
import urllib3

from .config import MAX_BYTES

FETCH_TIMEOUT = 15.0


def fetch(url):
    if os.getenv("PIXMELD_REMOTE") != "1":
        raise ValueError("remote sources are disabled")
    return _run_helper([sys.executable, "-m", "pixmeld.remote"], url, FETCH_TIMEOUT)


def _run_helper(command, url, timeout):
    # The system resolver and slow streaming reads may outlive socket timeouts.
    # A killable process lets one wall-clock deadline bound all redirects and IO.
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as process:
        try:
            data, detail = process.communicate(
                url.encode("utf-8"), timeout=max(0, deadline - time.monotonic())
            )
        except subprocess.TimeoutExpired as exc:
            process.kill()
            process.communicate()
            raise ValueError("remote deadline exceeded") from exc
    if process.returncode:
        raise ValueError(
            detail.decode(errors="replace").strip() or "remote asset unavailable"
        )
    return data


def _download(url):
    deadline = time.monotonic() + FETCH_TIMEOUT
    for _ in range(4):
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (443, None)
        ):
            raise ValueError("expected a public HTTPS asset on port 443")
        host = parsed.hostname.encode("idna").decode("ascii")
        ips = [
            ipaddress.ip_address(a[4][0])
            for a in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        ]
        if not ips or any(
            not ip.is_global or ip.is_multicast or getattr(ip, "ipv4_mapped", None)
            for ip in ips
        ):
            raise ValueError("remote destination is unavailable")
        pool = urllib3.HTTPSConnectionPool(
            str(ips[0]),
            port=443,
            server_hostname=host,
            assert_hostname=host,
            ca_certs=certifi.where(),
            cert_reqs="CERT_REQUIRED",
        )
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError("remote deadline exceeded")
            response = pool.urlopen(
                "GET",
                (parsed.path or "/") + ("?" + parsed.query if parsed.query else ""),
                headers={"Host": host, "Accept-Encoding": "identity"},
                preload_content=False,
                redirect=False,
                retries=False,
                timeout=urllib3.Timeout(total=remaining, read=min(3, remaining)),
            )
            try:
                if response.status in (
                    301,
                    302,
                    303,
                    307,
                    308,
                ) and response.headers.get("location"):
                    url = urljoin(url, response.headers["location"])
                    continue
                if response.status != 200:
                    raise ValueError("remote asset could not be retrieved")
                data = bytearray()
                for part in response.stream(65536, decode_content=False):
                    if len(data) + len(part) > MAX_BYTES or time.monotonic() > deadline:
                        raise ValueError("remote asset exceeds fetch limits")
                    data.extend(part)
                return bytes(data)
            finally:
                response.close()
        finally:
            pool.close()
    raise ValueError("too many redirects")


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(_download(sys.stdin.buffer.read(32769).decode("utf-8")))
    except (ValueError, OSError, urllib3.exceptions.HTTPError):
        sys.exit("invalid or unavailable remote asset")
