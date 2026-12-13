"""Compare foreground IoU and symmetric boundary F1 within two pixels."""

import argparse
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageFilter, ImageOps

from pixmeld.masks import predict_mask

CORPUS = Path(__file__).parent / "corpus"


def portraits():
    for name in ("daley", "harris", "joplin"):
        im = Image.open(CORPUS / (name + ".png")).convert("RGBA")
        truth = im.getchannel("A")
        y, x = np.indices((im.height, im.width))
        field = (
            44
            + ((x + 2 * y) % 153) * 0.45
            + 17 * np.sin(x / 11.0)
            + 11 * np.cos(y / 9.0)
        ).astype("uint8")
        background = Image.fromarray(
            np.stack(
                [field, np.roll(field, 25, axis=0), np.roll(field, 17, axis=1)], axis=-1
            )
        )
        background.paste(im, mask=truth)
        yield name, background, truth
    yield (
        "powell",
        Image.open(CORPUS / "powell-scene.jpg"),
        Image.open(CORPUS / "powell-mask.png"),
    )


def boundary(mask):
    return ImageChops.difference(mask, mask.filter(ImageFilter.MinFilter(3)))


def scores(ref, pred):
    a = ref.point(lambda x: 255 * (x >= 128))
    b = pred.point(lambda x: 255 * (x >= 128))
    aa, bb = np.asarray(a) > 0, np.asarray(b) > 0
    ba, bbnd = boundary(a), boundary(b)

    def matched(x, y):
        edges = np.asarray(x) > 0
        return (
            float(np.mean((np.asarray(y.filter(ImageFilter.MaxFilter(5))) > 0)[edges]))
            if edges.any()
            else 0
        )

    precision, recall = matched(bbnd, ba), matched(ba, bbnd)
    return {
        "iou": round(float((aa & bb).sum() / (aa | bb).sum()), 4),
        "boundary_f1": round(2 * precision * recall / max(precision + recall, 1e-8), 4),
    }


def run(args):
    groups = ["portrait", "portrait-fast", "fast", "quality"] + (
        ["original"] if args.original else []
    )
    cases = list(portraits())
    masks = {}
    reports = {}
    for group in groups:
        rows = {}
        for name, im, truth in cases:
            if group == "original":
                import httpx

                buf = io.BytesIO()
                im.save(buf, "PNG")
                res = httpx.post(
                    args.original + "/api/v1/images/remove-background",
                    files={"file": ("portrait.png", buf.getvalue(), "image/png")},
                    data={"cropEmptyRegions": "false", "outputFormat": "png"},
                    timeout=120,
                )
                res.raise_for_status()
                mask = (
                    Image.open(io.BytesIO(res.content)).convert("RGBA").getchannel("A")
                )
            else:
                mask = predict_mask(im, group)
            rows[name] = scores(truth, mask)
            masks[name, group] = mask
        reports[group] = dict(
            cases=rows,
            mean={
                k: round(sum(r[k] for r in rows.values()) / len(rows), 4)
                for k in ("iou", "boundary_f1")
            },
        )
    if args.sheet:
        from PIL import ImageDraw

        sheet = Image.new("RGB", (len(groups) * 2 * 160, len(cases) * 185), "#ddd")
        draw = ImageDraw.Draw(sheet)
        for row, (name, im, _) in enumerate(cases):
            for col, group in enumerate(groups):
                for i, color in enumerate(("#fafafa", "#23242b")):
                    view = Image.new("RGB", im.size, color)
                    view.paste(im, mask=masks[name, group])
                    x = (col * 2 + i) * 160
                    y = row * 185
                    sheet.paste(ImageOps.contain(view, (158, 160)), (x, y))
                    draw.text((x, y + 162), name + " " + group, fill="black")
        sheet.save(args.sheet)
    return reports


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--original", help="baseline HTTP server started with REMBG_MODEL=u2net"
    )
    p.add_argument("--sheet")
    print(json.dumps(run(p.parse_args()), indent=2))
