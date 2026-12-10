import os
from pathlib import Path


def integer(name, default, minimum=1):
    value = int(os.getenv("PIXMELD_" + name, default))
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    return value


def root():
    return Path(os.getenv("PIXMELD_DATA", ".pixmeld")).resolve()


MAX_BYTES = integer("MAX_BYTES", 10 * 1024**2)
MAX_PIXELS = integer("MAX_PIXELS", 16_000_000)
MAX_MEMORY = integer("TASK_MEMORY_MIB", 512) * 1024**2
MAX_FRAMES = integer("MAX_FRAMES", 64)
TIMEOUT = integer("TASK_SECONDS", 120)
TTL = integer("TTL_SECONDS", 86400)
MAX_QUEUE = integer("MAX_QUEUE", 32)
MAX_OUTPUT = integer("MAX_OUTPUT_BYTES", 32 * 1024**2)
MODEL = "u2netp"


def model_path():
    return Path(os.environ.get("U2NET_HOME", root() / "models")) / (MODEL + ".onnx")
