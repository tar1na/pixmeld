"""Compare PixMeld with other self-hosted background removers on the same inputs.

Portraits: PixMeld's models against rembg's, on the four references in bench/corpus,
scored with bench/quality.py. Logos: PixMeld against bgone and pixel on generated logos
whose true transparency and colors are known. Every tool runs its own released code
on one CPU thread, and every run is timed on the same photo or logo.

    python bench/compare_tools.py --rembg-python /path/to/rembg-env/bin/python \\
        --bgone /path/to/bgone --pixel /path/to/dir-with-background-engine.mjs

rembg needs its own environment (pip install "rembg[cpu]"); bgone is the Rust CLI
(cargo install bgone); for pixel, give a directory holding its lib/background-engine.mjs
with sharp installed next to it. Leave a tool out to skip it.
"""

import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
import quality  # noqa: E402

from pixmeld.engine import render  # noqa: E402
from pixmeld.masks import predict_mask, refine_edges  # noqa: E402
from pixmeld.recipe import Recipe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PHOTO = ROOT / "docs/images/demo/speaker-stage.jpg"
REMBG_MODELS = ("u2net", "u2net_human_seg", "isnet-general-use", "birefnet-portrait")
PIXMELD_MODELS = ("portrait", "portrait-fast", "fast", "quality")

REMBG = r"""
import json, sys, time
from pathlib import Path
import onnxruntime as ort
from PIL import Image
from rembg import new_session, remove
model, src, dst, photo = sys.argv[1:5]
opts = ort.SessionOptions(); opts.intra_op_num_threads = 1; opts.inter_op_num_threads = 1
session = new_session(model, sess_opts=opts, providers=["CPUExecutionProvider"])
Path(dst).mkdir(parents=True, exist_ok=True)
for p in sorted(Path(src).glob("*.png")):
    remove(Image.open(p), session=session).save(Path(dst) / p.name)
img = Image.open(photo); remove(img, session=session); times = []
for _ in range(5):
    t = time.perf_counter(); remove(img, session=session); times.append(time.perf_counter() - t)
print(json.dumps(sorted(times)[2]))
"""

PIXEL = r"""
import { readFile, writeFile, readdir } from 'node:fs/promises'
import { join } from 'node:path'
const [engine, strategy, src, dst, timed] = process.argv.slice(2)
const { removeBackgroundToBuffer } = await import(join(engine, 'background-engine.mjs'))
for (const name of (await readdir(src)).filter((n) => n.endsWith('.png')).sort()) {
  const out = await removeBackgroundToBuffer(await readFile(join(src, name)), { strategy, format: 'png' })
  await writeFile(join(dst, name), out.buffer)
}
const input = await readFile(timed); const times = []
for (let i = 0; i < 11; i++) {
  const t = performance.now(); await removeBackgroundToBuffer(input, { strategy, format: 'png' }); times.push(performance.now() - t)
}
console.log(JSON.stringify(times.slice(1).sort((a, b) => a - b)[5] / 1000))
"""


# ---------- portraits ----------


def portraits(args, work):
    cases = list(quality.portraits())
    src = work / "portraits"
    src.mkdir()
    for name, im, _ in cases:
        im.convert("RGB").save(src / f"{name}.png")
    results = {}
    photo = Image.open(PHOTO)
    for profile in PIXMELD_MODELS:
        # PixMeld's AI cutout: the model's mask, then edge refinement (the default).
        def cut(im):
            return refine_edges(im, predict_mask(im, profile))  # noqa: B023

        masks = {name: cut(im) for name, im, _ in cases}
        cut(photo)
        times = []
        for _ in range(5):
            t = time.perf_counter()
            cut(photo)
            times.append(time.perf_counter() - t)
        results[f"PixMeld {profile}"] = (masks, sorted(times)[2])
    if args.rembg_python:
        env = os.environ | {
            "U2NET_HOME": str(args.rembg_models),
            "OMP_NUM_THREADS": "1",
        }
        for model in REMBG_MODELS:
            dst = work / f"rembg-{model}"
            out = subprocess.run(
                [args.rembg_python, "-c", REMBG, model, src, dst, PHOTO],
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )
            masks = {
                name: Image.open(dst / f"{name}.png").convert("RGBA").getchannel("A")
                for name, _, _ in cases
            }
            results[f"rembg {model}"] = (
                masks,
                json.loads(out.stdout.strip().splitlines()[-1]),
            )
    report = {}
    for tool, (masks, seconds) in results.items():
        rows = {name: quality.scores(truth, masks[name]) for name, _, truth in cases}
        people = [rows[n] for n in ("daley", "harris", "powell")]
        report[tool] = {
            "cases": rows,
            "people_mean": {
                k: round(float(np.mean([r[k] for r in people])), 3)
                for k in ("iou", "boundary_f1")
            },
            "seconds_1200x800": round(seconds, 3),
        }
    return report


# ---------- logos ----------

BACKGROUNDS = {
    "white": (255, 255, 255),
    "cream": (244, 239, 230),
    "grey": (138, 143, 152),
    "navy": (27, 42, 74),
    "red": (200, 50, 47),
}
SCALE = 4


def _font(px):
    return ImageFont.load_default(px * SCALE)


def _logos():
    """Five logos drawn at 4x: (straight-alpha RGBA, solid colors)."""
    W, H, S = 1000 * SCALE, 600 * SCALE, SCALE

    def canvas():
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        return im, ImageDraw.Draw(im)

    out = {}
    im, d = canvas()
    c = (23, 44, 52, 255)
    d.ellipse((120 * S, 200 * S, 320 * S, 400 * S), fill=c)
    d.ellipse((165 * S, 245 * S, 275 * S, 355 * S), fill=(0, 0, 0, 0))
    d.text((360 * S, 300 * S), "NORTHWIND", font=_font(92), fill=c, anchor="lm")
    out["mono"] = (im, [c[:3]])
    im, d = canvas()
    a, b = (20, 140, 140, 255), (240, 140, 40, 255)
    d.polygon([(130 * S, 420 * S), (230 * S, 180 * S), (330 * S, 420 * S)], fill=a)
    d.ellipse((205 * S, 330 * S, 305 * S, 430 * S), fill=b)
    d.text((380 * S, 270 * S), "Tide", font=_font(110), fill=a, anchor="lm")
    d.text((380 * S, 380 * S), "& Ember", font=_font(80), fill=b, anchor="lm")
    out["two-color"] = (im, [a[:3], b[:3]])
    im, d = canvas()
    c = (40, 40, 48, 255)
    for i in range(7):
        d.line(
            (140 * S + i * 18 * S, 180 * S, 260 * S + i * 18 * S, 420 * S),
            fill=c,
            width=6,
        )
    d.ellipse((120 * S, 170 * S, 400 * S, 430 * S), outline=c, width=2 * S)
    d.text((440 * S, 280 * S), "fineline studio", font=_font(44), fill=c, anchor="lm")
    d.text(
        (442 * S, 340 * S),
        "architecture, interiors, objects",
        font=_font(15),
        fill=c,
        anchor="lm",
    )
    out["thin"] = (im, [c[:3]])
    shape = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(shape)
    d.rounded_rectangle((140 * S, 170 * S, 400 * S, 430 * S), radius=60 * S, fill=255)
    d.text((450 * S, 300 * S), "Aurora", font=_font(120), fill=255, anchor="lm")
    t = np.clip(
        0.6 * np.linspace(0, 1, W)[None, :] + 0.4 * np.linspace(0, 1, H)[:, None], 0, 1
    )[..., None]
    top, bottom = np.array([120, 60, 200.0]), np.array([240, 90, 110.0])
    fa = np.asarray(shape, dtype="float64")[..., None] / 255
    blur = shape.filter(ImageFilter.GaussianBlur(14 * S))
    sa = (
        np.asarray(ImageChops.offset(blur, 10 * S, 14 * S), dtype="float64")[..., None]
        / 255
        * 0.4
    )
    oa = fa + sa * (1 - fa)
    rgb = (top * (1 - t) + bottom * t) * fa + 20 * sa * (1 - fa)
    rgb = rgb / np.maximum(oa, 1e-6)
    im = Image.fromarray(
        np.dstack([rgb, oa * 255]).round().clip(0, 255).astype("uint8"), "RGBA"
    )
    out["gradient-shadow"] = (im, [tuple(top.astype(int)), tuple(bottom.astype(int))])
    im, d = canvas()
    c = (243, 227, 160, 255)
    d.regular_polygon((250 * S, 300 * S, 120 * S), 6, fill=c)
    d.text((420 * S, 300 * S), "Sunmeadow", font=_font(96), fill=c, anchor="lm")
    out["pale"] = (im, [c[:3]])
    return {
        k: (
            v.convert("RGBa").resize((1000, 600), Image.Resampling.BOX).convert("RGBA"),
            cs,
        )
        for k, (v, cs) in out.items()
    }


def _jpeg(im, q, noise=0.0, seed=0):
    if noise:
        a = np.asarray(im, dtype="float64") + np.random.default_rng(seed).normal(
            0, noise, (im.height, im.width, 3)
        )
        im = Image.fromarray(a.round().clip(0, 255).astype("uint8"))
    f = io.BytesIO()
    im.save(f, "JPEG", quality=q)
    return Image.open(f).convert("RGB")


def _paper(w, h, base, seed):
    from scipy import ndimage

    rng = np.random.default_rng(seed)
    low = ndimage.zoom(rng.normal(0, 1, (4, 6)), (h / 4, w / 6), order=3)[:h, :w]
    shade = 1 + 0.06 * low / max(np.abs(low).max(), 1e-6)
    grain = ndimage.gaussian_filter(rng.normal(0, 7, (h, w)), 0.8)
    return np.clip(
        np.array(base, "float64") * shade[..., None] + grain[..., None], 0, 255
    )


def logo_set(folder):
    """Logos on solid colors (PNG, JPEG 85, JPEG 60 with noise) and on two papers."""
    cases = {}
    for k, (logo, colors) in enumerate(_logos().items()):
        name, (rgba, solid) = logo, colors
        a = np.asarray(rgba, dtype="float64")
        al = a[..., 3:] / 255

        def over(bg):
            return Image.fromarray(
                (a[..., :3] * al + bg * (1 - al)).round().clip(0, 255).astype("uint8")
            )

        for j, (bname, bg) in enumerate(BACKGROUNDS.items()):
            if min(np.linalg.norm(np.array(c) - bg) for c in solid) < 80:
                continue  # the logo would be unreadable on this color
            flat = over(np.array(bg, "float64"))
            for enc, im in (
                ("png", flat),
                ("jpeg85", _jpeg(flat, 85)),
                ("jpeg60", _jpeg(flat, 60, 3, 10 * k + j)),
            ):
                cases[f"{name}-{bname}-{enc}"] = (im, rgba, enc)
        for j, base in enumerate(((250, 250, 247), (238, 228, 205))):
            im = _jpeg(over(_paper(1000, 600, base, 100 * k + j)), 85)
            cases[f"{name}-paper{j}-paper"] = (im, rgba, "paper")
    folder.mkdir()
    for case, (im, _, _) in cases.items():
        im.save(folder / f"{case}.png")
    return cases


def _band(t):
    from scipy import ndimage

    hard = t >= 0.5
    k = np.ones((2 * 3 + 1,) * 2, bool)
    return (ndimage.binary_dilation(hard, k) != ndimage.binary_erosion(hard, k)) | (
        (t > 0.004) & (t < 0.996)
    )


def score_logo(truth, pred):
    t = np.asarray(truth.getchannel("A"), dtype="float64") / 255
    ft = np.asarray(truth.convert("RGB"), dtype="float64") / 255
    pred = pred.convert("RGBA")
    p = np.asarray(pred.getchannel("A"), dtype="float64") / 255
    fp = np.asarray(pred.convert("RGB"), dtype="float64") / 255
    L = lambda x: Image.fromarray((x * 255).round().astype("uint8"))  # noqa: E731
    row = quality.scores(L(t), L(p))
    band = _band(t)
    row["edge_error"] = float((np.abs(p - t)[band] * 255).mean())
    row["leftover_pct"] = float((p[t == 0] > 8 / 255).mean() * 100)
    row["lost_pct"] = float((p[t >= 0.98] < 0.5).mean() * 100)
    fringe = []
    for c in ((0.98, 0.98, 0.98), (0.137, 0.141, 0.169)):
        B = np.array(c)
        a = np.abs(
            fp * p[..., None]
            + B * (1 - p[..., None])
            - (ft * t[..., None] + B * (1 - t[..., None]))
        )
        fringe.append(a.mean(axis=2)[band | (t > 0)].mean() * 255)
    row["fringe"] = float(np.mean(fringe))
    return row


def logos(args, work):
    src = work / "logos"
    cases = logo_set(src)
    timed = src / "mono-white-png.png"
    tools = {}
    recipe = Recipe.model_validate(
        {"operations": [{"op": "cutout"}], "output": {"format": "png"}}
    )
    out = work / "pixmeld-logo"
    out.mkdir()
    for case in cases:
        (out / f"{case}.png").write_bytes(
            render((src / f"{case}.png").read_bytes(), recipe)
        )
    data = timed.read_bytes()
    render(data, recipe)
    times = []
    for _ in range(10):
        t = time.perf_counter()
        render(data, recipe)
        times.append(time.perf_counter() - t)
    tools["PixMeld logo cutout"] = (out, float(np.median(times)))
    if args.bgone:
        env = os.environ | {"RAYON_NUM_THREADS": "1"}
        for label, extra in (("bgone", []), ("bgone --fg auto", ["--fg", "auto"])):
            out = work / label.replace(" ", "").replace("-", "")
            subprocess.run(
                [args.bgone, str(src / "*.png"), "--out-dir", str(out), *extra],
                env=env,
                check=True,
                capture_output=True,
            )
            for p in out.glob("*-bgone.png"):
                p.rename(out / p.name.replace("-bgone", ""))
            times = []
            for _ in range(6):
                t = time.perf_counter()
                subprocess.run(
                    [args.bgone, str(timed), str(work / "bgone-time.png"), *extra],
                    env=env,
                    check=True,
                    capture_output=True,
                )
                times.append(time.perf_counter() - t)
                (work / "bgone-time.png").unlink()
            tools[label] = (out, float(np.median(times[1:])))
    if args.pixel:
        script = work / "pixel-run.mjs"
        script.write_text(PIXEL)
        for strategy in ("logo", "smooth"):
            out = work / f"pixel-{strategy}"
            out.mkdir()
            run = subprocess.run(
                [
                    "node",
                    str(script),
                    str(Path(args.pixel).resolve()),
                    strategy,
                    str(src),
                    str(out),
                    str(timed),
                ],
                env=os.environ | {"UV_THREADPOOL_SIZE": "1", "VIPS_CONCURRENCY": "1"},
                check=True,
                capture_output=True,
                text=True,
            )
            tools[f"pixel {strategy}"] = (out, json.loads(run.stdout.strip()))
    report = {}
    for tool, (folder, seconds) in tools.items():
        rows = {
            case: score_logo(truth, Image.open(folder / f"{case}.png"))
            for case, (_, truth, _) in cases.items()
        }
        by = {}
        for enc in ("png", "jpeg85", "jpeg60", "paper"):
            sub = [rows[c] for c, (_, _, e) in cases.items() if e == enc]
            by[enc] = {k: round(float(np.mean([r[k] for r in sub])), 3) for k in sub[0]}
        everything = list(rows.values())
        by["all"] = {
            k: round(float(np.mean([r[k] for r in everything])), 3)
            for k in everything[0]
        }
        report[tool] = {"by_input": by, "seconds_1000x600": round(seconds, 3)}
    return report, len(cases)


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--rembg-python", help="Python interpreter with rembg installed")
    p.add_argument(
        "--rembg-models",
        default=Path.home() / ".u2net",
        type=Path,
        help="rembg model folder",
    )
    p.add_argument("--bgone", help="path to the bgone binary")
    p.add_argument(
        "--pixel", help="folder with pixel's background-engine.mjs and sharp"
    )
    p.add_argument("--only", choices=["portraits", "logos"])
    args = p.parse_args()
    os.environ.setdefault("PIXMELD_NATIVE_THREADS", "1")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        result = {}
        if args.only != "logos":
            result["portraits"] = portraits(args, work)
        if args.only != "portraits":
            result["logos"], result["logo_images"] = logos(args, work)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
