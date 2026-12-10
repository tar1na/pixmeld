"""Start one server, exercise four HTTP workloads and sample whole-tree RSS."""

import argparse
import io
import json
import math
import os
import statistics
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import psutil
from fixtures import corpus
from PIL import Image


def run(args):
    legacy = bool(args.legacy)
    cwd = Path(args.legacy or ".").resolve()
    exe = str(cwd / ".venv" / "bin" / "python")
    endpoint = "app.main:app" if legacy else "pixmeld.api:app"
    base = f"http://127.0.0.1:{args.port}"
    inputs = corpus()
    thumb = {"op": "resize", "width": 320, "height": 320}
    cases = {
        "thumbnail": (
            "photo.jpg",
            [thumb],
            "jpeg",
            "resize",
            {"maxWidth": 320, "outputFormat": "jpeg", "jpegQuality": 85},
        ),
        "logo": (
            "logo.png",
            [{"op": "logo.v1", "cutout": {"method": "alpha"}, "color": "#000000"}],
            "png",
            "process-logo",
            {"action": "solid:black", "use_rembg": "false", "margin": 4},
        ),
    }
    for method in ["chroma", "ai"]:
        cases[method] = (
            "portrait.png",
            [
                {
                    "op": "portrait.v1",
                    "cutout": {"method": method},
                    "layout": {"width": 800, "height": 600},
                }
            ],
            "png",
            "compose-speaker",
            {
                "position": "center",
                "canvas_width": 800,
                "canvas_height": 600,
                "subject_scale": 0.85,
                "use_rembg": str(method == "ai").lower(),
            },
        )
    if args.profile != "fast":
        if legacy:
            raise ValueError("use --profile with PixMeld only")
        cases["ai"][1][0]["cutout"]["model"] = args.profile
    with (
        tempfile.TemporaryDirectory() as temp,
        open(args.log, "w") as out,
        httpx.Client(base_url=base, timeout=240, trust_env=False) as client,
    ):
        env = os.environ | {
            "PIXMELD_DATA": temp,
            "UPLOAD_DIR": temp,
            "PROCESSED_DIR": temp,
            "REMBG_MODEL": "u2netp",
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "NUMBA_NUM_THREADS": "1",
            "VIPS_CONCURRENCY": "1",
        }
        start = time.monotonic()
        server = subprocess.Popen(
            [exe, "-m", "uvicorn", endpoint, "--port", str(args.port)],
            cwd=cwd,
            env=env,
            stdout=out,
            stderr=out,
        )
        stop = threading.Event()
        samples = []
        worker_pids = {}
        worker_peaks = {}

        def sample():
            proc = psutil.Process(server.pid)
            while not stop.wait(0.1):
                try:
                    for lane, pid in list(worker_pids.items()):
                        memory = psutil.Process(pid).memory_info().rss
                        worker_peaks[lane] = max(worker_peaks.get(lane, 0), memory)
                    samples.append(
                        sum(
                            p.memory_info().rss
                            for p in [proc, *proc.children(recursive=True)]
                            if p.is_running()
                        )
                    )
                except psutil.NoSuchProcess:
                    pass

        monitor = threading.Thread(target=sample)
        monitor.start()

        def render(case):
            filename, ops, fmt, old, fields = cases[case]
            start = time.monotonic()
            mime = "image/jpeg" if filename.endswith(".jpg") else "image/png"
            resp = client.post(
                "/api/v1/images/" + old if legacy else "/v1/render",
                files={"file": (filename, inputs[filename], mime)},
                data=fields
                if legacy
                else {
                    "recipe": json.dumps(
                        {"operations": ops, "output": {"format": fmt, "quality": 85}}
                    )
                },
            )
            if resp.status_code != 200:
                raise RuntimeError(f"{case}: {resp.status_code} {resp.text[:180]}")
            elapsed = time.monotonic() - start
            Image.open(io.BytesIO(resp.content)).verify()
            return elapsed

        def summary(times):
            return {
                "p50_ms": round(statistics.median(times) * 1000, 1),
                "p95_ms": round(
                    sorted(times)[math.ceil(0.95 * len(times)) - 1] * 1000, 1
                ),
            }

        report = {}
        try:
            while time.monotonic() - start < 180:
                if server.poll() is not None:
                    raise RuntimeError("server failed; see log")
                try:
                    if client.get("/health").is_success:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.05)
            else:
                raise RuntimeError("startup timed out")
            report["startup_ms"] = round((time.monotonic() - start) * 1000)
            if not legacy:
                workers = client.get("/metrics").json()["workers"]
                worker_pids.update({w["lane"]: w["pid"] for w in workers})
            for name in cases:
                cold = render(name)
                t = time.monotonic()
                times = [render(name) for _ in range(args.samples)]
                report[name] = summary(times) | {
                    "first_ms": round(cold * 1000),
                    "requests_per_second": round(
                        len(times) / (time.monotonic() - t), 2
                    ),
                }
            with ThreadPoolExecutor(2) as pool:
                start = time.monotonic()
                ai = pool.submit(lambda: [render("ai") for _ in range(args.samples)])
                images = [render("thumbnail") for _ in range(args.samples)]
                ai.result()
                report["mixed_thumbnail"] = summary(images)
                report["mixed_requests_per_second"] = round(
                    2 * args.samples / (time.monotonic() - start), 2
                )
            report["peak_process_tree_rss_mib"] = round(max(samples) / 1024**2)
            report["peak_worker_rss_mib"] = {
                lane: round(size / 1024**2) for lane, size in worker_peaks.items()
            }
            report["samples_per_case"] = args.samples
            return report
        finally:
            stop.set()
            monitor.join()
            server.terminate()
            try:
                server.wait(10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profile", choices=["fast", "quality"], default="fast")
    p.add_argument("--legacy", help="baseline checkout with a .venv")
    p.add_argument("--port", type=int, default=19403)
    p.add_argument("--samples", type=int, default=10)
    p.add_argument("--log", required=True)
    print(json.dumps(run(p.parse_args()), indent=2))
