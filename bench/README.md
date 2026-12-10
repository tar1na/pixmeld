# HTTP benchmark

Measured on an Intel Core i9-9880H Mac with 32 GiB RAM, macOS 15, Python 3.11.15 and local SSD. Both servers used the same generated input bytes, cached u2netp model and one thread per native compute library. The old service ran one Uvicorn process. PixMeld ran one API supervisor and one worker per lane. No container CPU or memory quota was applied. These measurements describe this host and these recipes.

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
uv sync --locked --extra ai --python 3.11
uv run --no-sync pixmeld model fetch
export U2NET_HOME="$PWD/.pixmeld/models"
uv run --no-sync python bench/compare.py --log /tmp/pixmeld-bench.log
```

The runner starts an isolated server, checks every HTTP result decodes, samples RSS, and prints JSON. For the original checkout, supply `--legacy /path/to/checkout` with its dependencies in .venv. The original source was 0ab20d3. Its original lockfile cannot install ONNX Runtime on Intel macOS, so the baseline used the installed versions in [baseline-macos-requirements.txt](results/baseline-macos-requirements.txt), including ONNX Runtime 1.23.2 and rembg 2.0.69. Renders use equivalent dimensions and encoding quality. The synthetic photo is deliberately noisy. Test sources are generated in memory and need no third-party assets.

[Full baseline measurements](results/baseline-intel-mac.json) · [Full PixMeld measurements](results/pixmeld-intel-mac.json)
