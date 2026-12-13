"""Verify provisioned model files once per filesystem identity in each process."""

import hashlib
import os
import stat
from functools import lru_cache
from threading import Lock

from . import config as cfg

_lock = Lock()


# Windows reports device, file index and change time differently through a path and
# through an open file, so there only size and modification time are compared.
WINDOWS = os.name == "nt"


def _identity(st):
    if WINDOWS:
        return st.st_size, st.st_mtime_ns
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


@lru_cache(maxsize=8)
def _check(path, identity, digest, size):
    with path.open("rb") as file:
        opened = os.fstat(file.fileno())
        if opened.st_size != size:
            return "size mismatch"
        if _identity(opened) != identity:
            return "file changed during verification"
        actual = hashlib.file_digest(file, "sha256").hexdigest()
        if _identity(os.fstat(file.fileno())) != identity:
            return "file changed during verification"
    return None if actual == digest else "checksum mismatch"


def _inspect_file(path, digest, size):
    try:
        with _lock:
            st = path.stat()
            identity = _identity(st)
            if not stat.S_ISREG(st.st_mode):
                return True, "expected a regular file"
            problem = _check(path, identity, digest, size)
            if _identity(path.stat()) != identity:
                problem = "file changed during verification"
            return True, problem
    except FileNotFoundError:
        return False, "file missing"
    except OSError:
        return True, "file unreadable"


def inspect_model(profile):
    present, problem = True, None
    # A profile can have several files; the first problem is reported.
    for path, _, digest, size in cfg.model_files(profile):
        present, problem = _inspect_file(path, digest, size)
        if problem:
            break
    return {
        "present": present,
        "verified": problem is None,
        "problem": problem,
        "repair": f"pixmeld model fetch {profile}" if problem else None,
    }
