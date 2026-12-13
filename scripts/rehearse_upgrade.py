"""Offline baseline -> candidate -> restored baseline rehearsal on disposable Docker volumes."""

import argparse
import hashlib
import json
import secrets
import subprocess
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

# The models the rehearsal copies from the donor and relies on. Newer releases list
# optional models too (portrait-fast, precise), which CI does not provision.
PROVISIONED = ("fast", "quality")


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def wait(check, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if value := check():
                return value
        except (URLError, ConnectionError, TimeoutError):
            pass
        time.sleep(0.15)
    raise RuntimeError(f"timed out waiting for {check}")


class Rehearsal:
    def __init__(self, args):
        self.args = args
        self.prefix = "pixmeld-qa-" + uuid.uuid4().hex[:12]
        self.container = None
        self.volumes = []
        self.key = secrets.token_urlsafe(24)
        self.who = {"Authorization": "Bearer " + self.key}

    def volume(self, role):
        name = docker("volume", "create", self.prefix + "-" + role)
        self.volumes.append(name)
        return name

    def start(self, image, volume, role):
        self.container = self.prefix + "-" + role
        docker(
            "run",
            "-d",
            "--init",
            "--rm",
            "--name",
            self.container,
            "-p",
            "127.0.0.1::8000",
            "-v",
            volume + ":/data",
            "-e",
            "PIXMELD_API_KEYS=" + self.key,
            image,
        )
        port = docker("port", self.container, "8000/tcp").split(":")[-1]
        self.url = "http://127.0.0.1:" + port
        wait(lambda: self.json("/ready")["ready"])

    def stop(self):
        if self.container:
            docker("stop", "--time", "20", self.container)
            self.container = None

    def request(self, path, **kwargs):
        with urlopen(Request(self.url + path, **kwargs), timeout=15) as result:
            return result.read()

    def json(self, path):
        return json.loads(self.request(path, headers=self.who))

    def submit(self, key, recipe):
        # A tiny ASCII PGM would be outside the allowlist. Generate a real RGB PNG.
        import struct
        import zlib

        def chunk(name, payload):
            return (
                struct.pack(">I", len(payload))
                + name
                + payload
                + struct.pack(">I", zlib.crc32(name + payload))
            )

        png = (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + b"\x20\x80\xa0" * 16) * 16))
            + chunk(b"IEND", b"")
        )
        boundary = "pixmeld-rehearsal"
        data = (
            b'--pixmeld-rehearsal\r\nContent-Disposition: form-data; name="recipe"\r\n\r\n'
            + json.dumps(recipe).encode()
            + b'\r\n--pixmeld-rehearsal\r\nContent-Disposition: form-data; name="file"; filename="input.png"\r\nContent-Type: image/png\r\n\r\n'
            + png
            + b"\r\n--pixmeld-rehearsal--\r\n"
        )
        return json.loads(
            self.request(
                "/v1/jobs",
                data=data,
                headers=self.who
                | {
                    "Idempotency-Key": key,
                    "Content-Type": "multipart/form-data; boundary=" + boundary,
                },
            )
        )

    def result(self, job):
        path = job["status_url"]

        def complete():
            row = self.json(path)
            if row["state"] == "failed":
                raise AssertionError(row)
            return row["state"] == "succeeded"

        wait(complete)
        result = self.request(path + "/result", headers=self.who)
        assert result.startswith(b"\x89PNG")
        return result

    def copy(self, source, dest):
        docker(
            "run",
            "--rm",
            "--user",
            "0",
            "-v",
            source + ":/src:ro",
            "-v",
            dest + ":/dest",
            "--entrypoint",
            "cp",
            self.args.candidate,
            "-a",
            "/src/.",
            "/dest/",
        )

    def check_jobs(self, done, pending, expected):
        assert self.result(done) == expected
        assert self.submit("first", {})["id"] == done["id"]
        try:
            self.request(
                done["status_url"], headers={"Authorization": "Bearer invalid"}
            )
        except HTTPError as exc:
            assert exc.code == 401
        else:
            raise AssertionError("invalid credential accepted")
        return self.result(pending)

    def run(self):
        live = self.volume("live")
        backup = self.volume("backup")
        restored = self.volume("restored")
        self.start(self.args.baseline, live, "baseline")
        docker(
            "run",
            "--rm",
            "--user",
            "0",
            "--volumes-from",
            self.args.model_source + ":ro",
            "-v",
            live + ":/dest",
            "--entrypoint",
            "cp",
            self.args.candidate,
            "-a",
            "/data/models",
            "/dest/",
        )
        assert all(self.json("/ready")["models"][p] for p in PROVISIONED)
        done = self.submit("first", {})
        expected = self.result(done)
        # Freeze the idle image worker so the baseline acknowledges the second job before shutdown.
        pid = next(
            w["pid"] for w in self.json("/metrics")["workers"] if w["lane"] == "image"
        )
        docker(
            "exec",
            self.container,
            "python",
            "-c",
            f"import os,signal;os.kill({int(pid)},signal.SIGSTOP)",
        )
        pending = self.submit("second", {"operations": [{"op": "resize", "width": 8}]})
        assert self.json(pending["status_url"])["state"] == "queued"
        self.stop()
        self.copy(live, backup)

        self.start(self.args.candidate, live, "candidate")
        assert self.json("/openapi.json")["info"]["version"] == self.args.version
        ready = self.json("/ready")
        assert all(ready["model_files"][p]["verified"] for p in ("fast", "quality"))
        queued = self.check_jobs(done, pending, expected)
        assert queued != expected
        ai = self.submit(
            "ai", {"operations": [{"op": "cutout", "method": "ai", "model": "fast"}]}
        )
        self.result(ai)
        self.stop()

        self.copy(backup, restored)
        self.start(self.args.baseline, restored, "rollback")
        assert (
            self.json("/openapi.json")["info"]["version"] == self.args.baseline_version
        )
        assert all(self.json("/ready")["models"][p] for p in PROVISIONED)
        # The restored baseline renders the queued job itself. Its encoder may differ
        # from the candidate's, so compare the PNG's width and height, not its bytes.
        assert self.check_jobs(done, pending, expected)[16:24] == queued[16:24]
        try:
            self.json(ai["status_url"])
        except HTTPError as exc:
            assert exc.code == 404
        else:
            raise AssertionError("post-backup job appeared after restore")
        print(
            json.dumps(
                {
                    "baseline": self.args.baseline_version,
                    "candidate": self.args.version,
                    "completed_result_sha256": hashlib.sha256(expected).hexdigest(),
                    "queued_result_sha256": hashlib.sha256(queued).hexdigest(),
                    "verified_models": list(PROVISIONED),
                    "candidate_inference": "passed",
                    "retry_and_auth": "passed",
                    "backup_restore": "passed",
                },
                indent=2,
            )
        )

    def clean(self):
        self.stop()
        for volume in reversed(self.volumes):
            # --rm removes a stopped container asynchronously, so its volume
            # can still be in use for a moment after docker stop returns.
            wait(
                lambda: (
                    subprocess.run(
                        ["docker", "volume", "rm", volume], capture_output=True
                    ).returncode
                    == 0
                ),
                30,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in (
        "baseline",
        "baseline-version",
        "candidate",
        "model-source",
        "version",
    ):
        p.add_argument("--" + name, required=True)
    rehearsal = Rehearsal(p.parse_args())
    try:
        rehearsal.run()
    finally:
        rehearsal.clean()
