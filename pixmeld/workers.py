"""Supervise replaceable render processes and fence late job completion."""

import asyncio
import json
import multiprocessing as mp
import os
import time

import psutil

from . import config as cfg
from .recipe import Recipe
from .store import Store


def log(event, **fields):
    print(json.dumps({"event": event, **fields}), flush=True)


def worker(path, lane, heartbeat):
    # Set native thread budgets before importing libraries.
    for name in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VIPS_CONCURRENCY",
        "NUMBA_NUM_THREADS",
    ):
        os.environ[name] = os.getenv("PIXMELD_NATIVE_THREADS", "1")
    import pyvips

    from .engine import BadImage, ModelUnavailable, render_result

    pyvips.cache_set_max(0)  # Keep request pixels out of the global operation cache.
    store = Store(path)
    heartbeat.value = 0
    while True:
        job = store.claim(lane)
        if not job:
            time.sleep(0.025)
            continue
        start = time.monotonic()
        heartbeat.value = start
        folder = store.files / job["id"]
        data = error = None
        timings = {}
        fmt = None
        code = 200
        try:
            recipe = Recipe.model_validate_json(job["recipe"])
            bg = folder / "background"
            encoded = render_result(
                (folder / "source").read_bytes(),
                recipe,
                bg.read_bytes() if bg.exists() else None,
                timings,
            )
            data, fmt = encoded.data, encoded.format
        except BadImage as exc:
            code, error = 422, str(exc)
        except ModelUnavailable as exc:
            code, error = 503, str(exc)
        except Exception as exc:
            code, error = 500, "image processing failed"
            log(
                "worker_error", kind=type(exc).__name__, message=str(exc), job=job["id"]
            )
        elapsed = time.monotonic() - start
        store.finish(job, data, error, code, elapsed, fmt)
        log(
            "render",
            job=job["id"],
            lane=lane,
            status=code,
            seconds=round(elapsed, 4),
            operations_seconds=timings,
        )
        heartbeat.value = 0


class Supervisor:
    def __init__(self, store):
        self.store = store
        self.ctx = mp.get_context("spawn")
        self.slots = []
        self.task = None

    def spawn(self, lane):
        stamp = self.ctx.Value("d", -1, lock=False)
        proc = self.ctx.Process(
            target=worker, args=(self.store.path, lane, stamp), daemon=True
        )
        proc.start()
        return (lane, proc, stamp)

    async def start(self):
        self.store.init()
        self.store.sweep(orphans=True)
        for lane, count in (
            ("image", cfg.integer("IMAGE_WORKERS", 1)),
            ("model", cfg.integer("MODEL_WORKERS", 1)),
        ):
            self.slots.extend(self.spawn(lane) for _ in range(count))
        self.task = asyncio.create_task(self.watch())

    async def watch(self):
        while True:
            await asyncio.sleep(0.5)
            for i, (lane, proc, stamp) in enumerate(self.slots):
                if (
                    stamp.value > 0
                    and time.monotonic() - stamp.value > cfg.TIMEOUT
                    and proc.is_alive()
                ):
                    log("timeout", lane=lane, pid=proc.pid)
                    proc.kill()
                if not proc.is_alive():
                    proc.join()
                    self.slots[i] = self.spawn(lane)
            await asyncio.to_thread(self.store.sweep)

    async def stop(self):
        self.task.cancel()
        try:
            await self.task
        except asyncio.CancelledError:
            pass
        for _, proc, _ in self.slots:
            if proc.is_alive():
                proc.terminate()
        for _, proc, _ in self.slots:
            await asyncio.to_thread(proc.join, 2)
            if proc.is_alive():
                proc.kill()
                proc.join()

    def memory(self):
        result = []
        for lane, p, _ in self.slots:
            try:
                result.append(
                    {
                        "lane": lane,
                        "pid": p.pid,
                        "rss_bytes": psutil.Process(p.pid).memory_info().rss,
                    }
                )
            except psutil.NoSuchProcess:
                pass
        return result
