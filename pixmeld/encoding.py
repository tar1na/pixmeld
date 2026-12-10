from . import config as cfg
from .pixels import BadImage


def encode_native(v, fmt, quality, lossless=False):
    if fmt == "jpeg":
        if v.hasalpha():
            v = v.flatten(background=[255, 255, 255])
        data = v.jpegsave_buffer(Q=quality, strip=True)
    elif fmt == "webp":
        data = v.webpsave_buffer(Q=quality, lossless=lossless, strip=True)
    else:
        data = v.pngsave_buffer(strip=True)
    if len(data) > cfg.MAX_OUTPUT:
        raise BadImage("encoded output exceeds configured limit")
    return data
