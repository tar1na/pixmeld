"""Verify provisioned model files once per filesystem identity in each process."""

import hashlib
import os
import stat
from functools import lru_cache
from threading import Lock

from . import config as cfg

_lock = Lock()


def _identity(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


@lru_cache(maxsize=8)
def _check(path, identity, digest, size):
    if identity[2] != size:
        return "size mismatch"
    with path.open("rb") as file:
        if _identity(os.fstat(file.fileno())) != identity:
            return "file changed during verification"
        actual = hashlib.file_digest(file, "sha256").hexdigest()
        if _identity(os.fstat(file.fileno())) != identity:
            return "file changed during verification"
    return None if actual == digest else "checksum mismatch"


def inspect_model(profile):
    path = cfg.model_path(profile)
    _, digest, size = cfg.MODELS[profile]
    present = True
    try:
        with _lock:
            st = path.stat()
            identity = _identity(st)
            if not stat.S_ISREG(st.st_mode):
                problem = "expected a regular file"
            else:
                problem = _check(path, identity, digest, size)
                if _identity(path.stat()) != identity:
                    problem = "file changed during verification"
    except FileNotFoundError:
        present = False
        problem = "file missing"
    except OSError:
        problem = "file unreadable"
    return {
        "present": present,
        "verified": problem is None,
        "problem": problem,
        "repair": f"pixmeld model fetch {profile}" if problem else None,
    }
