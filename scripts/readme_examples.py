"""Render the README's before-and-after examples through the HTTP API.

python scripts/readme_examples.py

Reads the inputs in docs/images/examples/*-before.jpg, posts each one to its
endpoint in-process, and writes the results next to them as WebP. Transparent
results are shown over a checkerboard so the cut-out edges are visible.
"""

import io
import json
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# A throwaway job store, and the models that `pixmeld model fetch` stores in a checkout
os.environ.setdefault("PIXMELD_DATA", tempfile.mkdtemp(prefix="pixmeld-examples-"))
os.environ.setdefault("U2NET_HOME", str(ROOT / ".pixmeld/models"))

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from pixmeld.api import app  # noqa: E402

DIR = ROOT / "docs/images/examples"
WIDTH = 480  # display width of each half in the README

# A scan's paper is not one flat color: a wider tolerance keys out its texture too
PAPER = {"tolerance": 110}


def logo_on(color, background):
    """A recipe that recolors the logo and centers it on a solid square."""
    return {
        "recipe": {
            "version": 1,
            "operations": [
                {"op": "logo.v1", "color": color, "cutout": PAPER},
                {
                    "op": "canvas",
                    "width": 800,
                    "height": 800,
                    "margin": 120,
                    "background": background,
                },
            ],
        }
    }


# result name: (input, endpoint, multipart text fields), where input names
# docs/images/examples/<input>-before.jpg or maps file fields to file names.
# The README shows the same requests.
EXAMPLES = {
    "product-after": ("product", "/v1/images/remove-background", {}),
    "portrait-after": (
        "portrait",
        "/v1/images/portrait",
        {
            "options": {
                "cutout": {"method": "ai", "model": "quality"},
                "layout": {
                    "width": 800,
                    "height": 960,
                    "background": "#dce4ef",
                    "headroom": 0.08,
                    "fill_below_headroom": True,
                    "shadow": True,
                },
            }
        },
    ),
    "portrait-new-background": (
        {"file": "portrait-before.jpg", "background": "portrait-background.jpg"},
        "/v1/images/portrait",
        {
            "options": {
                "cutout": {"method": "ai", "model": "quality"},
                "layout": {
                    "width": 800,
                    "height": 960,
                    "background_asset": "background",
                    "background_blur": 6,
                    "headroom": 0.08,
                    "fill_below_headroom": True,
                    "shadow": True,
                },
            }
        },
    ),
    "logo-after": (
        "logo",
        "/v1/images/logo",
        {"options": {"cutout": PAPER, "padding": 24}},
    ),
    "logo-black-on-white": ("logo", "/v1/render", logo_on("#000000", "#ffffff")),
    "logo-white-on-black": ("logo", "/v1/render", logo_on("#ffffff", "#000000")),
    "photo-after": (
        "photo",
        "/v1/render",
        {
            "recipe": {
                "version": 1,
                "operations": [
                    {
                        "op": "adjust",
                        "lighten": 0.06,
                        "contrast": 1.2,
                        "saturation": 1.25,
                    },
                    {"op": "effect", "kind": "local_contrast"},
                    {"op": "effect", "kind": "sharpen", "radius": 1},
                ],
                "output": {"format": "jpeg", "quality": 90},
            }
        },
    ),
    "photo-grayscale": (
        "photo",
        "/v1/render",
        {
            "recipe": {
                "version": 1,
                "operations": [
                    {"op": "effect", "kind": "local_contrast"},
                    {"op": "effect", "kind": "grayscale"},
                    {"op": "effect", "kind": "autocontrast"},
                    {"op": "adjust", "contrast": 1.15},
                    {"op": "effect", "kind": "sharpen", "radius": 1},
                ],
                "output": {"format": "jpeg", "quality": 90},
            }
        },
    ),
    "autocontrast-after": (
        "autocontrast",
        "/v1/images/effect",
        {"options": {"kind": "autocontrast"}},
    ),
    "denoise-after": ("denoise", "/v1/images/effect", {"options": {"kind": "denoise"}}),
    "outline-after": (
        "outline",
        "/v1/images/enhance",
        {"options": {"style": "outline"}},
    ),
}


def checkerboard(size, cell=12):
    board = Image.new("RGB", size, "#ffffff")
    tile = Image.new("RGB", (cell, cell), "#e6e6e6")
    for y in range(0, size[1], cell):
        for x in range((y // cell) % 2 * cell, size[0], cell * 2):
            board.paste(tile, (x, y))
    return board


def display(img):
    img = img.copy()
    img.thumbnail((WIDTH, WIDTH * 2), Image.Resampling.LANCZOS)
    if img.mode == "RGBA":
        board = checkerboard(img.size)
        board.paste(img, mask=img.getchannel("A"))
        return board
    return img.convert("RGB")


def main():
    with TestClient(app) as client:
        for name, (inputs, endpoint, fields) in EXAMPLES.items():
            if isinstance(inputs, str):
                inputs = {"file": f"{inputs}-before.jpg"}
            r = client.post(
                endpoint,
                files={
                    field: (f, (DIR / f).read_bytes(), "image/jpeg")
                    for field, f in inputs.items()
                },
                data={k: json.dumps(v) for k, v in fields.items()},
            )
            r.raise_for_status()
            result = Image.open(io.BytesIO(r.content))
            display(result).save(DIR / f"{name}.webp", quality=82, method=6)
            print(name, endpoint, result.size, result.mode)


if __name__ == "__main__":
    main()
