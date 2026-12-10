import hashlib
import io
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from pixmeld import config
from pixmeld.api import app
from pixmeld.model_files import inspect_model
from pixmeld.recipe import Recipe
from pixmeld.remote import _run_helper
from pixmeld.store import Store


def test_concurrent_retries_after_expiry_before_sweep(tmp_path):
    store = Store(tmp_path)
    store.init()
    key = store.submit("a", "key", Recipe(), b"first", None)["id"]
    job = store.claim("image")
    store.finish(job, b"result", None, 200, 0.01)
    with store.connect(True) as db:
        db.execute("UPDATE jobs SET expires=0 WHERE id=?", (key,))
    with ThreadPoolExecutor(4) as threads:
        rows = list(
            threads.map(
                lambda _: store.submit("a", "key", Recipe(), b"replacement", None),
                range(8),
            )
        )
    ids = {row["id"] for row in rows}
    assert len(ids) == 1 and key not in ids
    new_id = ids.pop()
    assert store.get(new_id, "a") and not store.get(key, "a")
    store.sweep()
    assert (store.files / new_id / "source").read_bytes() == b"replacement"
    assert not (store.files / key).exists()


@pytest.mark.parametrize("stage", ["dns", "body"])
def test_fetch_deadline_reaps_helper(tmp_path, stage):
    # Both simulations run the real redirect/download loop without using the network.
    pidfile = tmp_path / "pid"
    script = """
import io, os, sys, time
from pathlib import Path
from unittest.mock import patch, MagicMock
from pixmeld.remote import _download
pidfile=Path(sys.argv[1])
def slow(*args,**kwargs):
    pidfile.write_text(str(os.getpid()))
    time.sleep(30)
response=MagicMock(status=200)
response.stream=slow
with patch('socket.getaddrinfo') as lookup, patch('urllib3.HTTPSConnectionPool') as pool:
    lookup.return_value=[(None,None,None,None,('93.184.216.34',443))]
    if sys.argv[2]=='dns': lookup.side_effect=slow
    pool.return_value.urlopen.return_value=response
    _download(sys.stdin.read())
"""
    start = time.monotonic()
    with pytest.raises(ValueError, match="deadline"):
        _run_helper(
            [sys.executable, "-c", script, str(pidfile), stage],
            "https://asset.example/file",
            1.5,
        )
    assert time.monotonic() - start < 5
    with pytest.raises(ProcessLookupError):
        os.kill(int(pidfile.read_text()), 0)


def test_model_integrity_in_readiness_and_inference(tmp_path, monkeypatch):
    monkeypatch.setenv("PIXMELD_DATA", str(tmp_path))
    monkeypatch.setenv("U2NET_HOME", str(tmp_path / "models"))
    model = b"reference bytes"
    monkeypatch.setitem(
        config.MODELS, "fast", ("u2netp", hashlib.sha256(model).hexdigest(), len(model))
    )
    path = config.model_path()
    path.parent.mkdir(parents=True)
    with TestClient(app) as c:
        for _ in range(150):
            if c.get("/ready").status_code == 200:
                break
            time.sleep(0.05)
        assert not c.get("/ready").json()["model_files"]["fast"]["present"]
        path.write_bytes(model)
        assert inspect_model("fast")["verified"]
        assert c.get("/ready").json()["model_files"]["fast"]["verified"]
        replacement = path.with_suffix(".tmp")
        replacement.write_bytes(b"X" * len(model))
        replacement.replace(path)
        state = c.get("/ready").json()
        assert state["ready"] and not state["models"]["fast"]
        assert state["model_files"]["fast"]["problem"] == "checksum mismatch"
        path.write_bytes(b"x")
        assert inspect_model("fast")["problem"] == "size mismatch"
        image = io.BytesIO()
        Image.new("RGB", (5, 5), "red").save(image, "PNG")
        result = c.post(
            "/v1/images/remove-background",
            files={"file": ("a.png", image.getvalue(), "image/png")},
        )
        assert result.status_code == 503 and "pixmeld model fetch fast" in result.text
