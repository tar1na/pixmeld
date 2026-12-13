"""Run the README's speaker and sponsor demo against a real PixMeld server.

    python scripts/batch_demo.py [--portrait-model portrait-fast] [--timings-only]

Starts `pixmeld serve` on a free port with a throwaway data directory, posts
every docs/images/demo/speaker-*.jpg with examples/speaker-card.json and the
event backdrop docs/images/demo/backdrop.jpg, the product photo
docs/images/examples/product-before.jpg to remove-background, and every
docs/images/demo/logo-*.jpg with examples/sponsor-light.json and
examples/sponsor-dark.json, one request at a time. It samples the memory of the
server's whole process tree every 100 ms, writes the before and after images
the README shows to docs/images/demo, and prints the timings as JSON.

--portrait-model runs the speaker cards with another portrait model, such as
portrait-fast; --timings-only leaves the README images as they are.
"""

import argparse
import io
import json
import os
import platform
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import psutil
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "docs/images/demo"
EXAMPLES = ROOT / "docs/images/examples"
# The fictional speakers in the demo photos, in file name order
SPEAKERS = {
    "speaker-stage": ("Mei Tanaka", "CTO, Bluvane Robotics"),
    "speaker-studio": ("Samuel Adeyemi", "CEO, Kestrelia"),
}


def cpu_name():
    """The CPU model on macOS or Linux, for the record of where the demo ran."""
    try:
        return subprocess.check_output(
            ["sysctl", "-n", "machdep.cpu.brand_string"], text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        pass
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.machine()


def recipe(name, portrait_model=None):
    text = (ROOT / "examples" / f"{name}.json").read_text()
    if not portrait_model:
        return text
    data = json.loads(text)
    for op in data["operations"]:
        if op["op"] == "portrait.v1":
            op.setdefault("cutout", {"method": "ai"})["model"] = portrait_model
    return json.dumps(data)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def tile(images, columns, cell, background, gap=16):
    """Fit each image inside an equal cell and lay the cells out in a grid."""
    rows = -(-len(images) // columns)
    sheet = Image.new(
        "RGB",
        (columns * cell[0] + (columns + 1) * gap, rows * cell[1] + (rows + 1) * gap),
        background,
    )
    for k, img in enumerate(images):
        img = img.convert("RGBA")
        img.thumbnail(cell, Image.Resampling.LANCZOS)
        x = gap + (k % columns) * (cell[0] + gap) + (cell[0] - img.width) // 2
        y = gap + (k // columns) * (cell[1] + gap) + (cell[1] - img.height) // 2
        sheet.paste(img, (x, y), img)
    return sheet


def speaker_gallery(cards, width=560, gap=36, page="#0b1020"):
    """Lay the cards out as a two-column speaker gallery with names below."""
    bold, small = ImageFont.load_default(30), ImageFont.load_default(22)
    height = round(width * 1.25)
    cell = (width, height + 96)
    rows = -(-len(cards) // 2)
    gallery = Image.new(
        "RGB", (2 * width + 3 * gap, rows * cell[1] + (rows + 1) * gap), page
    )
    draw = ImageDraw.Draw(gallery)
    corners = Image.new("L", (width, height))
    ImageDraw.Draw(corners).rounded_rectangle((0, 0, width - 1, height - 1), 18, 255)
    for k, (name, img) in enumerate(cards.items()):
        x = gap + (k % 2) * (width + gap)
        y = gap + (k // 2) * (cell[1] + gap)
        photo = img.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
        gallery.paste(photo, (x, y), corners)
        person, role = SPEAKERS[name]
        draw.text((x + 4, y + height + 18), person, font=bold, fill="#ffffff")
        draw.text((x + 4, y + height + 58), role, font=small, fill="#8fb4d8")
    return gallery


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portrait-model", help="portrait model for the speaker cards")
    parser.add_argument(
        "--timings-only", action="store_true", help="do not write images"
    )
    args = parser.parse_args()
    port = free_port()
    with tempfile.TemporaryDirectory() as data:
        env = os.environ | {"PIXMELD_DATA": data}
        env.setdefault("U2NET_HOME", str(ROOT / ".pixmeld/models"))
        server = subprocess.Popen(
            [Path(sys.executable).parent / "pixmeld", "serve", "--port", str(port)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        peak, stop = [0], threading.Event()

        def sample():
            proc = psutil.Process(server.pid)
            while not stop.wait(0.1):
                try:
                    tree = [proc, *proc.children(recursive=True)]
                    peak[0] = max(peak[0], sum(p.memory_info().rss for p in tree))
                except psutil.NoSuchProcess:
                    pass

        monitor = threading.Thread(target=sample)
        monitor.start()
        timings, results = [], {}
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=300
            ) as client:
                for _ in range(300):
                    try:
                        if client.get("/ready").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.1)
                jobs = [
                    (p.stem, "speaker-card") for p in sorted(DEMO.glob("speaker-*.jpg"))
                ]
                jobs += [
                    (p.stem, style)
                    for p in sorted(DEMO.glob("logo-*.jpg"))
                    for style in ("sponsor-light", "sponsor-dark")
                ]
                jobs.insert(2, ("product-before", "remove-background"))
                backdrop = (DEMO / "backdrop.jpg").read_bytes()
                for name, style in jobs:
                    folder = DEMO if style != "remove-background" else EXAMPLES
                    files = {
                        "file": (
                            f"{name}.jpg",
                            (folder / f"{name}.jpg").read_bytes(),
                            "image/jpeg",
                        )
                    }
                    if style == "speaker-card":
                        files["background"] = ("backdrop.jpg", backdrop, "image/jpeg")
                    start = time.monotonic()
                    if style == "remove-background":
                        r = client.post("/v1/images/remove-background", files=files)
                    else:
                        r = client.post(
                            "/v1/render",
                            files=files,
                            data={"recipe": recipe(style, args.portrait_model)},
                        )
                    r.raise_for_status()
                    timings.append((name, style, round(time.monotonic() - start, 3)))
                    results[name, style] = Image.open(io.BytesIO(r.content))
        finally:
            stop.set()
            monitor.join()
            server.terminate()
            server.wait()

    if args.timings_only:
        return report(timings, peak[0], args.portrait_model)
    speakers = sorted(p.stem for p in DEMO.glob("speaker-*.jpg"))
    logos = sorted(p.stem for p in DEMO.glob("logo-*.jpg"))
    tile(
        [Image.open(DEMO / f"{n}.jpg") for n in speakers], 2, (480, 480), "#d0d7de"
    ).save(DEMO / "speakers-before.jpg", quality=85, optimize=True)
    speaker_gallery({n: results[n, "speaker-card"] for n in speakers}).save(
        DEMO / "speakers-after.webp", quality=85, method=6
    )
    tile([Image.open(DEMO / f"{n}.jpg") for n in logos], 2, (480, 320), "#d0d7de").save(
        DEMO / "logos-before.jpg", quality=85, optimize=True
    )
    light = tile([results[n, "sponsor-light"] for n in logos], 2, (480, 240), "#ffffff")
    dark = tile([results[n, "sponsor-dark"] for n in logos], 2, (480, 240), "#111827")
    wall = Image.new("RGB", (light.width, light.height + dark.height))
    wall.paste(light)
    wall.paste(dark, (0, light.height))
    wall.save(DEMO / "logos-after.webp", quality=90, method=6)
    report(timings, peak[0], args.portrait_model)


def report(timings, peak, portrait_model):
    seconds = [t for *_, t in timings]
    print(
        json.dumps(
            {
                "portrait_model": portrait_model or "portrait",
                "requests": [
                    {"image": n, "recipe": s, "seconds": t} for n, s, t in timings
                ],
                "total_seconds": round(sum(seconds), 2),
                "peak_process_tree_rss_mib": round(peak / 2**20),
                "cpu": cpu_name(),
                "cpu_count": os.cpu_count(),
                "memory_gib": round(psutil.virtual_memory().total / 2**30),
                "system": f"{platform.system()} {platform.release()}",
                "python": platform.python_version(),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
