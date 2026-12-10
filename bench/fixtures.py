"""Generate repeatable project-owned inputs. Run with an output directory."""

import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def encode(im, fmt, **kwargs):
    f = io.BytesIO()
    im.save(f, fmt, **kwargs)
    return f.getvalue()


def corpus():
    rng = np.random.default_rng(42)
    texture = rng.integers(10, 210, size=(1600, 2400, 3), dtype=np.uint8)
    photo = Image.fromarray(texture)
    portrait = Image.new("RGB", (960, 1080), "white")
    d = ImageDraw.Draw(portrait)
    d.ellipse((315, 100, 660, 540), fill="#ae7d64")
    for x in range(330, 650, 3):
        d.line(
            (x, 280, x - 24, 112 + int((x - 480) ** 2 / 340)), fill="#655950", width=2
        )
    d.ellipse((100, 520, 885, 1430), fill="#ddd9d2")
    d.rectangle((451, 450, 552, 560), fill="#ae7d64")
    logo = Image.new("RGBA", (700, 420))
    d = ImageDraw.Draw(logo)
    d.rounded_rectangle((48, 70, 650, 350), radius=60, fill="#283748")
    d.ellipse((245, 130, 445, 290), fill=(0, 0, 0, 0))
    return {
        "photo.jpg": encode(photo, "JPEG", quality=87),
        "portrait.png": encode(portrait, "PNG"),
        "logo.png": encode(logo, "PNG"),
    }


if __name__ == "__main__":
    path = Path(sys.argv[1])
    path.mkdir(parents=True, exist_ok=True)
    for name, data in corpus().items():
        (path / name).write_bytes(data)
