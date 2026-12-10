import io
import json
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from pixmeld import config
from pixmeld.api import app
from pixmeld.recipe import Recipe
from pixmeld.store import Conflict, Full, Store


def png():
    buf = io.BytesIO()
    Image.new("RGBA", (20, 10), "#558844").save(buf, "PNG")
    return buf.getvalue()


def test_claim_recovery_and_fencing(tmp_path, monkeypatch):
    s = Store(tmp_path)
    s.init()
    monkeypatch.setattr(config, "MAX_QUEUE", 1)
    req = Recipe()
    with ThreadPoolExecutor(4) as pool:
        ids = list(
            pool.map(lambda _: s.submit("a", "once", req, b"one", None)["id"], range(8))
        )
    assert len(set(ids)) == 1
    with pytest.raises(Conflict):
        s.submit("a", "once", req, b"two", None)
    with pytest.raises(Full):
        s.submit("b", None, req, b"one", None)
    first = s.claim("image")
    second_store = Store(tmp_path)
    with s.connect(True) as db:
        db.execute("UPDATE jobs SET lease=0")
    second_store.sweep()
    second = second_store.claim("image")
    assert second["attempt"] == 2
    s.finish(first, b"stale", None, 200, 0.1)
    assert s.get(ids[0], "a")["status"] == "running"
    second_store.finish(second, b"good", None, 200, 0.2)
    assert s.get(ids[0], "b") is None
    assert (s.files / ids[0] / "result.png").read_bytes() == b"good"
    with s.connect(True) as db:
        db.execute("UPDATE jobs SET expires=0")
    s.sweep()
    assert not list(s.files.iterdir()) and s.get(ids[0], "a") is None


def test_http_jobs_restart_and_sync(tmp_path, monkeypatch):
    monkeypatch.setenv("PIXMELD_DATA", str(tmp_path))
    monkeypatch.setenv("PIXMELD_API_KEYS", "alice,bob")
    headers = {"Authorization": "Bearer alice"}
    body = {
        "files": {"file": ("a.png", png(), "image/png")},
        "data": {
            "recipe": json.dumps(
                {
                    "operations": [{"op": "resize", "width": 8, "height": 8}],
                    "output": {"format": "webp"},
                }
            )
        },
    }
    with TestClient(app) as c:
        assert c.post("/v1/render", **body).status_code == 401
        accepted = c.post(
            "/v1/jobs", headers=headers | {"Idempotency-Key": "1"}, **body
        )
        assert accepted.status_code == 202, accepted.text
        url = accepted.json()["status_url"]
        assert c.get(url, headers={"Authorization": "Bearer bob"}).status_code == 404
    with TestClient(app) as c:
        for _ in range(160):
            job = c.get(url, headers=headers).json()
            if job["state"] == "succeeded":
                break
            time.sleep(0.05)
        res = c.get(url + "/result", headers=headers)
        assert res.status_code == 200, res.text[:100] if res.status_code != 200 else ""
        assert res.headers["content-type"] == "image/webp"
        assert Image.open(io.BytesIO(res.content)).size == (8, 4)
        assert c.post("/v1/render", headers=headers, **body).content == res.content
        assert c.get("/v1/recipe-schema").json()["properties"]["operations"]
        assert c.get("/openapi.json").status_code == 200
        assert len(list((tmp_path / "artifacts").iterdir())) == 1
        assert (
            c.post(
                "/v1/render",
                headers=headers,
                files={"file": ("bad", b"bad")},
                data={"recipe": "{}"},
            ).status_code
            == 422
        )
        assert (
            c.post(
                "/v1/render",
                headers=headers,
                json={"source": "https://example.com/image.jpg", "recipe": {}},
            ).status_code
            == 422
        )


def test_host_policy(monkeypatch):
    from pixmeld.remote import fetch

    monkeypatch.setenv("PIXMELD_REMOTE", "1")
    with pytest.raises(ValueError):
        fetch("https://127.0.0.1/image")


def test_worker_death_retries_then_fails(tmp_path):
    s = Store(tmp_path)
    s.init()
    key = s.submit("local", None, Recipe(), png(), None)["id"]
    for _ in range(2):
        assert s.claim("image")
        with s.connect(True) as db:
            db.execute("UPDATE jobs SET lease=0")
        s.sweep()
    row = s.get(key, "local")
    assert row["status"] == "failed" and row["code"] == 503 and not s.claim("image")


def test_supervisor_recovers_after_real_worker_exit(tmp_path, monkeypatch):
    monkeypatch.setenv("PIXMELD_DATA", str(tmp_path))
    with TestClient(app) as c:
        supervisor = app.state.workers
        lane, old, _ = supervisor.slots[0]
        old.kill()
        for _ in range(120):
            if supervisor.slots[0][1].pid != old.pid:
                break
            time.sleep(0.05)
        assert supervisor.slots[0][1].pid != old.pid and lane == "image"
        res = c.post(
            "/v1/render",
            files={"file": ("a.png", png(), "image/png")},
            data={"recipe": "{}"},
        )
        assert res.status_code == 200
        assert c.get("/metrics").json()["render_totals"][0]["count"] == 1
