"""Remote-fetch destination policy and CORS configuration, without network access."""

import os
import subprocess
import sys

import pytest

from pixmeld import remote


class FakeResponse:
    def __init__(self, status, location=None, body=b"image"):
        self.status = status
        self.headers = {"location": location} if location else {}
        self.body = body

    def stream(self, *args, **kwargs):
        yield self.body

    def close(self):
        pass


class Network:
    """Stand-in for DNS and urllib3 that records every connection attempt."""

    def __init__(self, monkeypatch, hosts, responses):
        self.hosts = hosts
        self.responses = list(responses)
        self.pools = []
        monkeypatch.setattr(remote.socket, "getaddrinfo", self.resolve)
        monkeypatch.setattr(remote.urllib3, "HTTPSConnectionPool", self.pool)

    def resolve(self, host, port, type=None):
        return [(None, None, None, None, (ip, port)) for ip in self.hosts[host]]

    def pool(self, address, **kwargs):
        network = self

        class Pool:
            def urlopen(self, method, path, headers, **kwargs):
                network.pools[-1]["path"] = path
                network.pools[-1]["headers"] = headers
                return network.responses.pop(0)

            def close(self):
                pass

        self.pools.append({"address": address, **kwargs})
        return Pool()


PUBLIC = "93.184.216.34"


def test_connects_to_validated_address_with_tls_hostname(monkeypatch):
    net = Network(monkeypatch, {"cdn.example": [PUBLIC]}, [FakeResponse(200)])
    assert remote._download("https://cdn.example/a.png?size=2") == b"image"
    [pool] = net.pools
    assert pool["address"] == PUBLIC
    assert pool["server_hostname"] == pool["assert_hostname"] == "cdn.example"
    assert pool["cert_reqs"] == "CERT_REQUIRED"
    assert pool["path"] == "/a.png?size=2"
    assert pool["headers"]["Host"] == "cdn.example"


@pytest.mark.parametrize(
    "addresses",
    [
        ["10.0.0.5"],
        ["127.0.0.1"],
        ["169.254.169.254"],
        ["100.64.0.1"],
        ["::1"],
        ["fe80::1"],
        ["fd00::1"],
        ["::ffff:127.0.0.1"],
        ["224.0.0.1"],
        [PUBLIC, "192.168.1.1"],
    ],
)
def test_rejects_non_global_destinations(monkeypatch, addresses):
    net = Network(monkeypatch, {"assets.example": addresses}, [])
    with pytest.raises(ValueError, match="unavailable"):
        remote._download("https://assets.example/image.png")
    assert net.pools == []


@pytest.mark.parametrize(
    "url",
    [
        "http://assets.example/image.png",
        "https://assets.example:8443/image.png",
        "https://user:secret@assets.example/image.png",
        "https:///image.png",
        "file:///etc/passwd",
    ],
)
def test_rejects_unsupported_urls_before_lookup(monkeypatch, url):
    def lookup(*args, **kwargs):
        raise AssertionError("resolved a rejected URL")

    monkeypatch.setattr(remote.socket, "getaddrinfo", lookup)
    with pytest.raises(ValueError, match="port 443"):
        remote._download(url)


def test_redirect_target_is_validated_again(monkeypatch):
    net = Network(
        monkeypatch,
        {"cdn.example": [PUBLIC], "metadata.internal": ["169.254.169.254"]},
        [FakeResponse(302, "https://metadata.internal/latest")],
    )
    with pytest.raises(ValueError, match="unavailable"):
        remote._download("https://cdn.example/a.png")
    assert [p["address"] for p in net.pools] == [PUBLIC]


def test_redirect_to_plain_http_is_rejected(monkeypatch):
    Network(
        monkeypatch,
        {"cdn.example": [PUBLIC]},
        [FakeResponse(301, "http://cdn.example/a.png")],
    )
    with pytest.raises(ValueError, match="port 443"):
        remote._download("https://cdn.example/a.png")


def test_redirect_chain_is_bounded(monkeypatch):
    net = Network(
        monkeypatch,
        {"cdn.example": [PUBLIC]},
        [FakeResponse(302, "/again") for _ in range(4)],
    )
    with pytest.raises(ValueError, match="too many redirects"):
        remote._download("https://cdn.example/start")
    assert len(net.pools) == 4


def test_oversized_body_is_rejected(monkeypatch):
    Network(
        monkeypatch,
        {"cdn.example": [PUBLIC]},
        [FakeResponse(200, body=b"x" * (remote.MAX_BYTES + 1))],
    )
    with pytest.raises(ValueError, match="limits"):
        remote._download("https://cdn.example/big.png")


def run_api(code, **env):
    # CORS middleware is configured at import, so each case uses a fresh interpreter.
    return subprocess.run(
        [sys.executable, "-c", code],
        env=os.environ | env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_cors_wildcard_is_refused():
    result = run_api("import pixmeld.api", PIXMELD_CORS_ORIGINS="https://a.example,*")
    assert result.returncode != 0
    assert "use explicit PIXMELD_CORS_ORIGINS" in result.stderr


def test_cors_preflight_allows_only_configured_origins(tmp_path):
    code = """
from fastapi.testclient import TestClient
from pixmeld.api import app
def preflight(origin):
    return c.options("/v1/jobs", headers={
        "Origin": origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,idempotency-key",
    })
with TestClient(app) as c:
    ok = preflight("https://app.example")
    assert ok.status_code == 200, ok.text
    assert ok.headers["access-control-allow-origin"] == "https://app.example"
    allowed = ok.headers["access-control-allow-headers"].lower()
    assert "authorization" in allowed and "idempotency-key" in allowed
    denied = preflight("https://evil.example")
    assert "access-control-allow-origin" not in denied.headers
    plain = c.get("/health", headers={"Origin": "https://app.example"})
    assert "retry-after" in plain.headers["access-control-expose-headers"].lower()
"""
    result = run_api(
        code,
        PIXMELD_CORS_ORIGINS="https://app.example",
        PIXMELD_DATA=str(tmp_path),
    )
    assert result.returncode == 0, result.stderr
