"""Deployment checks shared by the CLI and service startup."""

import importlib.util
import os
import tempfile
from pathlib import Path

from . import config as cfg
from .model_files import inspect_model


class DeploymentError(ValueError):
    pass


def api_keys():
    inline = os.environ.get("PIXMELD_API_KEYS", "")
    filename = os.environ.get("PIXMELD_API_KEYS_FILE")
    if filename is not None:
        if inline.strip():
            raise DeploymentError(
                "configure either PIXMELD_API_KEYS or PIXMELD_API_KEYS_FILE"
            )
        try:
            inline = Path(filename).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise DeploymentError("cannot read PIXMELD_API_KEYS_FILE as UTF-8") from exc
    keys = [key.strip() for key in inline.replace("\n", ",").split(",") if key.strip()]
    if filename is not None and not keys:
        raise DeploymentError("PIXMELD_API_KEYS_FILE must contain a bearer key")
    return keys


def check(*, require_auth=False, required_models=()):
    keys = api_keys()
    flag = os.getenv("PIXMELD_REQUIRE_AUTH", "0")
    if flag not in {"0", "1"}:
        raise DeploymentError("PIXMELD_REQUIRE_AUTH must be 0 or 1")
    if (require_auth or flag == "1") and not keys:
        raise DeploymentError("authentication required; configure a bearer-key secret")
    profiles = set(required_models) | {
        s.strip()
        for s in os.getenv("PIXMELD_REQUIRED_MODELS", "").split(",")
        if s.strip()
    }
    if profiles.difference(cfg.MODELS):
        raise DeploymentError(
            "required model must be fast, portrait, portrait-fast or quality"
        )
    for profile in sorted(profiles):
        state = inspect_model(profile)
        if not state["verified"]:
            raise DeploymentError(
                f"{profile} model: {state['problem']}; run '{state['repair']}'"
            )
        if importlib.util.find_spec("onnxruntime") is None:
            raise DeploymentError("the required model needs pixmeld[ai]")
    root = cfg.root()
    try:
        for directory in (root, root / "artifacts"):
            directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=directory) as probe:
                probe.write(b"pixmeld")
                probe.flush()
                os.fsync(probe.fileno())
        db = root / "jobs.sqlite"
        if db.exists():
            with db.open("r+b"):
                pass
    except OSError as exc:
        raise DeploymentError(
            f"PixMeld cannot write its data volume at {root}"
        ) from exc
    return keys
