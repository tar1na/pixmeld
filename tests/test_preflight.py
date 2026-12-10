import pytest
from fastapi.testclient import TestClient

from pixmeld.api import app
from pixmeld.preflight import DeploymentError, check


def test_secret_auth_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("PIXMELD_DATA", str(tmp_path / "data"))
    monkeypatch.delenv("PIXMELD_API_KEYS", raising=False)
    monkeypatch.setenv("PIXMELD_REQUIRE_AUTH", "1")
    with pytest.raises(DeploymentError, match="authentication required"):
        check()
    secret = tmp_path / "keys"
    monkeypatch.setenv("PIXMELD_API_KEYS_FILE", str(secret))
    with pytest.raises(DeploymentError, match="cannot read"):
        check()
    secret.write_text("\n")
    with pytest.raises(DeploymentError, match="must contain"):
        check()
    secret.write_text("first\nsecond\n")
    monkeypatch.setenv("PIXMELD_API_KEYS", "inline")
    with pytest.raises(DeploymentError, match="either"):
        check()
    monkeypatch.delenv("PIXMELD_API_KEYS")
    assert check() == ["first", "second"]
    with TestClient(app) as c:
        assert c.get("/metrics").status_code == 401
        assert (
            c.get("/metrics", headers={"Authorization": "Bearer second"}).status_code
            == 200
        )


def test_required_model_and_storage(tmp_path, monkeypatch):
    monkeypatch.setenv("PIXMELD_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("U2NET_HOME", str(tmp_path / "weights"))
    monkeypatch.setenv("PIXMELD_REQUIRED_MODELS", "quality")
    with pytest.raises(DeploymentError, match="pixmeld model fetch quality"):
        check()
    monkeypatch.delenv("PIXMELD_REQUIRED_MODELS")
    (tmp_path / "data").write_bytes(b"file")
    with pytest.raises(DeploymentError, match="cannot write"):
        check()
