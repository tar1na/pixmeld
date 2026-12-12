# HTTP benchmark

Measured on an Intel Core i9-9880H Mac with 32 GiB RAM, macOS 15, Python 3.11.15 and local SSD. Both servers used the same generated input bytes, cached u2netp model and one thread per native compute library. The old service ran one Uvicorn process. PixMeld ran one API supervisor and one worker per lane. No container CPU or memory quota was applied. These measurements describe this host and these recipes.

The supported deployment target is Linux, x86-64 or arm64, in the release container, which these numbers do not cover. Repeat the benchmark on your own host before sizing a deployment.

| Warm operation | Baseline p50 / p95 | PixMeld p50 / p95 |
|---|---:|---:|
| JPEG thumbnail, 2400 × 1600 → fit inside 320 × 320 | 129 / 171 ms | 122 / 149 ms |
| Transparent logo recolor and trim | 43 / 94 ms | 38 / 52 ms |
| Solid-background portrait, 960 × 1080 → 800 × 600 | 590 / 686 ms | 122 / 159 ms |
| AI portrait, same layout | 949 / 1230 ms | 652 / 794 ms |
| Thumbnail while an AI portrait client runs | 152 / 207 ms | 120 / 128 ms |

Startup to /health was 3.68 s for the baseline and 0.75 s for PixMeld. PixMeld’s first thumbnail took 403 ms and its first AI portrait took 1.11 s. Mixed throughput measured 1.64 and 2.98 requests/s respectively. Peak aggregate RSS was 1033 MiB and 1086 MiB respectively. Aggregate RSS samples the process tree every 100 ms and can count shared pages more than once. HTTP health measures liveness; /ready also checks worker initialization.

Each warm row uses ten requests after a first request. At that sample size p95 is the slowest observed request. The mixed test uses two independent clients in a single process, one sending thumbnails, the other AI portraits. Total mixed throughput includes the time to finish both clients. These are similar user tasks with different rendering implementations. Image quality is checked separately. Repeat with representative production input before sizing a deployment.

## Repeat

```sh
uv sync --locked --extra ai --python 3.13
uv run --no-sync pixmeld model fetch
export U2NET_HOME="$PWD/.pixmeld/models"
uv run --no-sync python bench/compare.py --log /tmp/pixmeld-bench.log
```

The runner starts an isolated server, checks every HTTP result decodes, samples RSS, and prints JSON. For the original checkout, supply `--legacy /path/to/checkout` with its dependencies in .venv. The original source was 0ab20d3. Its original lockfile cannot install ONNX Runtime on Intel macOS, so the baseline ran on separately installed packages, including ONNX Runtime 1.23.2, rembg 2.0.69 and Starlette 0.48.0. The full list of those packages is no longer in the repository, because these rembg and Starlette versions have known security advisories; it is still in the git history, in commit 8c37ae1. Renders use equivalent dimensions and encoding quality. The synthetic photo is deliberately noisy. Test sources are generated in memory and need no third-party assets.

[Full baseline measurements](results/baseline-intel-mac.json) · [Full PixMeld measurements](results/pixmeld-intel-mac.json)

## 0.2.0rc1 comparison

Repeated on the Intel Mac described above, using the same operations, fixtures, model cache, thread settings and loopback HTTP harness. The comparison checkout was 8c37ae1. The final fast run had 20 warm requests per case; full U²-Net had 10. Times are milliseconds. Tail measurements on this laptop varied between runs.

| Operation | 0.1 fast p50 / p95 | RC fast p50 / p95 | RC quality p50 / p95 |
|---|---:|---:|---:|
| Thumbnail | 96 / 121 | 113 / 125 | 109 / 133 |
| Logo | 40 / 88 | 38 / 64 | 43 / 68 |
| Chroma portrait | 118 / 123 | 120 / 146 | 119 / 126 |
| AI portrait | 639 / 671 | 663 / 714 | 1452 / 1604 |
| Thumbnail during AI requests | 114 / 126 | 119 / 128 | 126 / 131 |

| Measurement | 0.1 fast | RC fast | RC quality |
|---|---:|---:|---:|
| Startup to liveness, ms | 710 | 623 | 591 |
| First AI request, ms | 862 | 1151 | 2325 |
| Warm AI requests/s | 1.56 | 1.49 | 0.68 |
| Mixed requests/s | 3.09 | 3.09 | 1.24 |
| Peak aggregate RSS, MiB | 1122 | 1115 | 1711 |
| Peak model worker RSS, MiB | unrecorded | 687 | 1328 |
| Peak image worker RSS, MiB | unrecorded | 273 | 249 |

Regression investigation: an initial ten-sample run showed slower fast-profile portrait tails. Redundant full-image copies in matting were removed. Two longer fast runs measured warm AI medians of 650 and 663 ms, versus 639 ms on the pre-upgrade checkout. Their p95s were 799 and 714 ms versus 671 ms. In operation logs, the final fast run's median model cutout took 580 ms versus 560 ms; median canvas composition took 16 ms in both. The final run's chroma p95 and thumbnail median still exceeded the matching baseline by over 10%; both were within 10% in the preceding repeat. Mixed throughput was 3.09 requests/s for both revisions in the final fast comparison. These measurements do not establish a universal latency improvement or guarantee.

[Matched pre-upgrade run](results/preupgrade-repeat.json) · [First RC repeat](results/rc-fast-repeat.json) · [Final fast run](results/rc-fast-final.json) · [Full-model run](results/rc-quality-final.json). Use `--profile quality` to repeat the full-model benchmark.
