import os
from pathlib import Path

try:
    from ._revision import SHA as BUILD_REVISION
except ImportError:
    BUILD_REVISION = ""  # Unstamped development checkout.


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
MODELS = {
    "fast": (
        "u2netp",
        "309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8",
        4574861,
    ),
    "quality": (
        "u2net",
        "8d10d2f3bb75ae3b6d527c77944fc5e7dcd94b29809d47a739a7a728a912b491",
        175997641,
    ),
    "portrait": (
        "ormbg",
        "89b47dd4fa46a76e91b06affeb5ec7881894a27792e41f7dfaf69987653f31d3",
        176182050,
    ),
    "portrait-fast": (
        "modnet",
        "07c308cf0fc7e6e8b2065a12ed7fc07e1de8febb7dc7839d7b7f15dd66584df9",
        25888640,
    ),
}
_REMBG = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
MODEL_URLS = {
    "fast": _REMBG + "u2netp.onnx",
    "quality": _REMBG + "u2net.onnx",
    # ormbg's ONNX export, pinned to one revision of schirrmacher/ormbg.
    "portrait": "https://huggingface.co/schirrmacher/ormbg/resolve/"
    "6253b318240ef7a8670017b88d242f9f87f5abeb/ormbg.onnx",
    # MODNet's FP32 ONNX export, pinned to one revision of Xenova/modnet.
    "portrait-fast": "https://huggingface.co/Xenova/modnet/resolve/"
    "fa2fa546052fba4c08921230a26cc69a333fca12/onnx/model.onnx",
}
# Fetched by `pixmeld model fetch` without a profile: objects and portraits.
DEFAULT_MODELS = ("fast", "portrait")


def model_path(profile="fast"):
    return Path(os.environ.get("U2NET_HOME", root() / "models")) / (
        MODELS[profile][0] + ".onnx"
    )
