"""Render the README's before-and-after examples through the HTTP API.

python scripts/readme_examples.py

Reads the inputs in docs/images/examples/*-before.jpg, posts each one to its
endpoint in-process, and writes the matching *-after.webp. Transparent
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

# name: (endpoint, multipart text fields); the README shows the same requests
EXAMPLES = {
    "product": ("/v1/images/remove-background", {}),
    "portrait": (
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
    "logo": ("/v1/images/logo", {"options": {"padding": 24}}),
    "photo": (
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
        for name, (endpoint, fields) in EXAMPLES.items():
            source = DIR / f"{name}-before.jpg"
            r = client.post(
                endpoint,
                files={"file": (source.name, source.read_bytes(), "image/jpeg")},
                data={k: json.dumps(v) for k, v in fields.items()},
            )
            r.raise_for_status()
            result = Image.open(io.BytesIO(r.content))
            display(result).save(DIR / f"{name}-after.webp", quality=82, method=6)
            print(name, endpoint, result.size, result.mode)


if __name__ == "__main__":
    main()
