import pyvips
from PIL import Image

from . import config as cfg


class BadImage(ValueError):
    pass


class ModelUnavailable(RuntimeError):
    pass


def budget(w, h, frames=1):
    # Peak estimate includes RGBA intermediates, float mask scratch and frame retention.
    if (
        min(w, h) < 1
        or w * h > cfg.MAX_PIXELS
        or w * h * (40 + 8 * frames) > cfg.MAX_MEMORY
    ):
        raise BadImage("image exceeds the pixel or working-memory limit")


def native(img):
    return pyvips.Image.new_from_memory(
        img.tobytes(), img.width, img.height, 4, "uchar"
    ).copy(interpretation="srgb")


def resize(img, w, h, fit):
    budget(w, h)
    v = native(img).thumbnail_image(
        w,
        height=h,
        size="force" if fit == "stretch" else "both",
        crop="centre" if fit == "cover" else "none",
    )
    return Image.frombytes("RGBA", (v.width, v.height), v.write_to_memory())


def mask_rank(mask, radius, dilate):
    v = pyvips.Image.new_from_memory(
        mask.tobytes(), mask.width, mask.height, 1, "uchar"
    )
    side = 2 * radius + 1
    rank = side - 1 if dilate else 0
    v = v.rank(side, 1, rank).rank(1, side, rank)
    return Image.frombytes("L", mask.size, v.write_to_memory())
