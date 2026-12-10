"""Generate before-and-after reference sheets for the three enhancement recipes."""

import argparse
import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageOps

from pixmeld.engine import render
from pixmeld.recipe import Recipe


def compare(destination, original):
    import httpx

    base = Path(__file__).resolve().parents[1]
    src = Image.open(base / "bench/corpus/powell-scene.jpg")
    rng = np.random.default_rng(42)
    noisy = Image.fromarray(
        np.clip(
            np.asarray(src) * 0.65 + rng.normal(0, 8, (src.height, src.width, 1)),
            0,
            255,
        ).astype("uint8")
    )
    labels = ["input", "photo", "detail", "denoise"] + (
        ["enhance", "enhance-wand", "advanced-filter"] if original else []
    )
    sheet = Image.new("RGB", (len(labels) * 160, 3 * 190), "white")
    for row, image in enumerate([ImageEnhance.Contrast(src).enhance(0.5), src, noisy]):
        f = io.BytesIO()
        image.save(f, "PNG")
        data = f.getvalue()
        for col, name in enumerate(labels):
            if col == 0:
                output = image
            elif col < 4:
                recipe = Recipe.model_validate_json(
                    (base / "examples" / (name + ".v1.json")).read_bytes()
                )
                output = Image.open(io.BytesIO(render(data, recipe)))
            else:
                res = httpx.post(
                    original + "/api/v1/images/" + name,
                    files={"file": ("input.png", data, "image/png")},
                    timeout=120,
                )
                res.raise_for_status()
                output = Image.open(io.BytesIO(res.content))
            sheet.paste(ImageOps.contain(output, (158, 165)), (col * 160, row * 190))
            ImageDraw.Draw(sheet).text((col * 160, row * 190 + 165), name, fill="black")
    sheet.save(destination)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("destination")
    p.add_argument("--original")
    args = p.parse_args()
    compare(args.destination, args.original)
