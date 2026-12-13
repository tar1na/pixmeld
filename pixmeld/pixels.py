import numpy as np
from PIL import Image
from scipy import ndimage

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


def resize(img, w, h, fit, plan=None):
    """Resize to fit a w x h box, with the geometry worked out on `plan` (default: img.size).

    A JPEG decoded at a reduced scale passes its full size as `plan`, so the result
    matches a full-size decode. Cover crops straight from the source, with no larger
    intermediate image.
    """
    budget(w, h)
    pw, ph = plan or img.size
    box = None
    if fit == "stretch":
        size = (w, h)
    else:
        scale = (max if fit == "cover" else min)(w / pw, h / ph)
        size = (max(1, round(pw * scale)), max(1, round(ph * scale)))
        if fit == "cover":
            left, top = (size[0] - w) // 2, (size[1] - h) // 2
            rx, ry = pw / size[0], ph / size[1]
            box = (left * rx, top * ry, (left + w) * rx, (top + h) * ry)
            size = (w, h)
    if (pw, ph) != img.size:
        fx, fy = img.width / pw, img.height / ph
        box = box or (0, 0, pw, ph)
        box = (box[0] * fx, box[1] * fy, box[2] * fx, box[3] * fy)
    return img.resize(size, Image.Resampling.LANCZOS, box=box)


def mask_rank(mask, radius, dilate):
    side = 2 * radius + 1
    rank = ndimage.maximum_filter if dilate else ndimage.minimum_filter
    return Image.fromarray(rank(np.asarray(mask), size=side, mode="nearest"))


def local_equalize(lum, tile=16, slope=2):
    """Contrast-limited histogram equalization over 2x2-tile windows.

    Each window's clipped cumulative histogram becomes a lookup table at a tile
    corner, and every pixel blends the four corner tables around it.
    """
    h, w = lum.shape
    ty, tx = -(-h // tile) + 2, -(-w // tile) + 2
    pad = np.pad(
        lum, ((tile, ty * tile - h - tile), (tile, tx * tile - w - tile)), "symmetric"
    )
    # Count levels per tile, one row of tiles at a time to keep memory low.
    column = (np.arange(tx * tile, dtype=np.int32) // tile * 256)[None, :]
    hist = np.empty((ty, tx * 256), np.uint16)
    for row in range(ty):
        block = pad[row * tile : (row + 1) * tile]
        hist[row] = np.bincount((column + block).ravel(), minlength=tx * 256)
    hist = hist.reshape(ty, tx, 256)
    win = hist[:-1, :-1] + hist[:-1, 1:] + hist[1:, :-1] + hist[1:, 1:]
    n = 4 * tile * tile
    kept = np.minimum(win, slope).astype(np.uint8)
    del hist, win
    # Counts clipped above the slope are spread evenly over all levels.
    over = n - kept.sum(-1, dtype=np.int32, keepdims=True)
    lut = np.cumsum(kept, -1, dtype=np.float32)
    lut += np.arange(1, 257, dtype=np.float32) * (over / 256).astype(np.float32)
    lut *= np.float32(255 / n)
    fx = (np.arange(w) + 0.5) / tile
    x0 = np.minimum(fx.astype(int), tx - 3)
    ax = (fx - x0).astype(np.float32)
    out = np.empty((h, w), np.uint8)
    for top in range(0, h, 256):
        rows = np.arange(top, min(h, top + 256))
        fy = (rows + 0.5) / tile
        y0 = np.minimum(fy.astype(int), ty - 3)[:, None]
        ay = (fy - y0[:, 0]).astype(np.float32)[:, None]
        t = lum[rows]
        a = lut[y0, x0, t] * (1 - ax) + lut[y0, x0 + 1, t] * ax
        b = lut[y0 + 1, x0, t] * (1 - ax) + lut[y0 + 1, x0 + 1, t] * ax
        out[rows] = np.clip(np.rint(a * (1 - ay) + b * ay), 0, 255)
    return out
