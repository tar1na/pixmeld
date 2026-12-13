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
    # SAM 2.1 tiny's image encoder; the rest of the model is in EXTRA_MODEL_FILES.
    "precise": (
        "sam2.1-hiera-tiny/vision_encoder",
        "4f30aacd3aaefbca81a0b7fe4c1fc96345570ea0a6f80ced599493d1b3be2e8c",
        354238,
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
    "precise": "https://huggingface.co/onnx-community/sam2.1-hiera-tiny-ONNX/resolve/"
    "b9034919d2d898944252ac8984061e0efa48ed21/onnx/vision_encoder.onnx",
}
# SAM 2.1 tiny (Apache-2.0) from onnx-community's ONNX export, pinned to one
# revision: the encoder's weights and the prompt decoder, next to the encoder.
_SAM = (
    "https://huggingface.co/onnx-community/sam2.1-hiera-tiny-ONNX/resolve/"
    "b9034919d2d898944252ac8984061e0efa48ed21/onnx/"
)
EXTRA_MODEL_FILES = {
    "precise": (
        (
            "sam2.1-hiera-tiny/vision_encoder.onnx_data",
            _SAM + "vision_encoder.onnx_data",
            "e83df9866a5afe68ea7f0f721f18f65137fc3acbf0da1c74e946d363e09c69cc",
            134084864,
        ),
        (
            "sam2.1-hiera-tiny/prompt_encoder_mask_decoder.onnx",
            _SAM + "prompt_encoder_mask_decoder.onnx",
            "874414704c5d686db7d206a35f6e15d26563d50c8c4468fccc6739bd7e491dcf",
            213114,
        ),
        (
            "sam2.1-hiera-tiny/prompt_encoder_mask_decoder.onnx_data",
            _SAM + "prompt_encoder_mask_decoder.onnx_data",
            "e9874d900dd4134ed60eab1e97910327c2419e0b2954485d8fd6e7f1a1470f47",
            20958208,
        ),
    ),
}
# Fetched by `pixmeld model fetch` without a profile: objects and portraits.
DEFAULT_MODELS = ("fast", "portrait")


def model_dir():
    return Path(os.environ.get("U2NET_HOME", root() / "models"))


def model_path(profile="fast"):
    return model_dir() / (MODELS[profile][0] + ".onnx")


def model_files(profile="fast"):
    """Every file of a model profile as (path, url, sha256, size)."""
    _, digest, size = MODELS[profile]
    files = [(model_path(profile), MODEL_URLS[profile], digest, size)]
    for name, url, digest, size in EXTRA_MODEL_FILES.get(profile, ()):
        files.append((model_dir() / name, url, digest, size))
    return files
