import io

from PIL import Image

from . import config as cfg
from .pixels import BadImage


def encode(img, fmt, quality, lossless=False):
    dest = io.BytesIO()
    if fmt == "jpeg":
        if img.getchannel("A").getextrema()[0] < 255:
            img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img)
        # Keep full-resolution color at high quality, as libjpeg tools do.
        img.convert("RGB").save(
            dest, "JPEG", quality=quality, subsampling=0 if quality >= 90 else 2
        )
    elif fmt == "webp":
        img.save(dest, "WEBP", quality=quality, lossless=lossless, method=4)
    else:
        img.save(dest, "PNG")
    data = dest.getvalue()
    if len(data) > cfg.MAX_OUTPUT:
        raise BadImage("encoded output exceeds configured limit")
    return data
