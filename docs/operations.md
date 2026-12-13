# Operating PixMeld

The API supervises an image worker and a model worker. Each worker claims one SQLite job at a time and publishes its output by atomic rename before marking it complete. Request-scoped scratch data lives under the configured data directory. Persist that whole directory on a local disk. Stop the service before copying it for backup. Use one supervisor per volume.

The image lane handles ordinary operations, PDF previews and chroma cutouts. A recipe containing an AI cutout uses the model lane. Foreground renders use the same bounded execution path as durable jobs. Queue saturation returns 429 with Retry-After. A job that loses its worker can be reclaimed after the execution deadline plus five seconds. Attempts are fenced so a stale worker cannot overwrite another attempt. Two failed worker leases exhaust the job. A processing or validation error fails directly.

| Variable | Default | Meaning |
|---|---:|---|
| PIXMELD_DATA | .pixmeld (container /data) | Database, input files, results and model cache |
| PIXMELD_IMAGE_WORKERS / PIXMELD_MODEL_WORKERS | 1 each | Independent concurrent render slots |
| PIXMELD_NATIVE_THREADS | 1 | CPU thread budget per worker for native libraries and ONNX inference |
| PIXMELD_MAX_QUEUE / PIXMELD_INGRESS | 32 per lane / 8 | Queued plus running jobs, and concurrent upload/fetch admissions |
| PIXMELD_TASK_SECONDS / PIXMELD_TTL_SECONDS | 120 / 86400 | Hard execution deadline and result lifetime after completion |
| PIXMELD_MAX_BYTES / PIXMELD_MAX_OUTPUT_BYTES | 10 MiB / 32 MiB | Byte limits per input asset and encoded result; set in bytes |
| PIXMELD_MAX_PIXELS / PIXMELD_MAX_FRAMES | 16000000 / 64 | Decoded image area and animated output frame cap |
| PIXMELD_TASK_MEMORY_MIB | 512 | Working-memory estimate for canvas and mask operations. Set the container memory limit separately to include codec and model allocations. |
| PIXMELD_STORAGE_MIB | 4096 | Aggregate reservation for job artifacts, including room for pending outputs |
| PIXMELD_REMOTE | 0 | Set to 1 to accept public HTTPS source and background URLs |
| PIXMELD_API_KEYS | empty | Comma-separated bearer keys; empty enables local shared identity |
| PIXMELD_API_KEYS_FILE | unset | File of comma- or newline-separated bearer keys; excludes PIXMELD_API_KEYS |
| PIXMELD_REQUIRE_AUTH | 0 | Set to 1 to refuse to start without a bearer key |
| PIXMELD_REQUIRED_MODELS | empty | Comma-separated profiles (fast, quality) that must be verified at startup |
| PIXMELD_CORS_ORIGINS | empty | Comma-separated exact browser origins; empty disables cross-origin access |
| PIXMELD_SOURCE_URL | archive of the stamped revision, else the repository | Exact corresponding source for the deployed version |
| PIXMELD_REVISION | build argument | Git commit used for the default source archive link |
| U2NET_HOME | PIXMELD_DATA/models | Directory holding the model files |

Expose additional overrides through the Compose service's environment, or supply them to docker run. Storage limits and deadlines also apply to synchronous renders. Larger jobs can be retried after capacity is available. Bound request size and upload time at the reverse proxy for a shared deployment. Set explicit CPU and memory limits appropriate to the host. Scale workers only after measuring representative images and model memory.

GET /health checks liveness. GET /ready verifies database access and worker initialization, and reports model provisioning separately. GET /metrics gives lane counts, oldest submission timestamps, worker RSS, and accumulated render outcomes and durations. Structured JSON logs record route duration, job elapsed time and per-operation timings. Watch queue age, failure codes, disk usage and total worker RSS under mixed traffic.

For a host upgrade, stop the container, retain the volume, switch to the next release's Compose file (or rebuild a checkout from the tested revision), start, and check readiness and an example render. Keep the prior image and volume backup for rollback.

## Multiple hosts

This release supports one host. The extension points are job submission/claim/completion and artifact reads/writes. For a distributed deployment, implement PostgreSQL claims with expiring leases and attempt fencing, and replace local artifacts with immutable object keys on S3-compatible storage. Publish the result pointer only after upload completes. Preserve the HTTP job contract. Qualify multi-host operation by killing workers on two separate machines, racing retries, and checking ownership, result integrity, expiry, and orphan cleanup. SQLite WAL volumes require a local filesystem.

## Browser clients

Set PIXMELD_CORS_ORIGINS to a comma-separated list of exact browser origins (scheme, host and optional port). The default disables cross-origin access. Browser clients may use Authorization, Content-Type and Idempotency-Key. CORS does not grant API access.

## Models

Run `pixmeld model fetch` with fast, portrait, portrait-fast, quality or precise inside the container. The short form provisions fast and portrait; in 0.2.4 and earlier it provisions fast only, and the other profiles do not exist. precise is SAM 2.1 tiny, four files that are fetched and verified together. Readiness reports each profile under models; the existing model_provisioned flag reports fast. AI and adaptive recipes use the inference lane. A model worker caches one session and releases it before switching profiles. Provision both for mixed traffic, allow space for the larger cache, and account for the higher measured RSS in the [benchmark report](../bench/README.md).

## Release verification

`/ready` includes model_files.fast and model_files.quality. A file can be present without being verified. PixMeld checks its pinned size and SHA-256, caching the result per process until its device, inode, size, modification time or change time changes. The existing model flags require verified weights and the inference runtime. Run the reported repair command inside the container if the file is missing or invalid. Healthy image workers can serve ordinary transforms with neither model installed.

For a clean, unmodified checkout, build with `PIXMELD_REVISION=$(git rev-parse HEAD) docker compose build`. The built image uses the pinned revision’s source archive by default. For local changes or a fork, set PIXMELD_SOURCE_URL to the corresponding source. Optional remote downloads run in a disposable process and have one 15-second deadline per asset. See the [release notes and rollback procedure](release-notes.md).


## Standalone deployments and releases

Use the [standalone kit](../deploy/README.md) for installs without a checkout. PIXMELD_API_KEYS_FILE reads comma- or newline-separated bearer keys at startup. An unreadable or empty file fails closed; using both inline keys and a key file is an error. PIXMELD_REQUIRE_AUTH=1 makes authentication mandatory. Set PIXMELD_REQUIRED_MODELS to a comma-separated list for deployments which must start with verified weights. Run `pixmeld preflight --require-auth --require-model fast` in the serving container as its normal UID to check that configuration.

A `v*` tag push runs the release pipeline described in the [release notes](release-notes.md). It builds the image once per platform (linux/amd64 and linux/arm64, each on its own architecture) with BuildKit SBOM and provenance, tests each one including the upgrade rehearsal, merges the tested images into one index, publishes that index with digests preserved, pulls it back on fresh runners of both platforms, exercises both deployment configurations and creates a draft GitHub release. Publishing the draft uploads its wheel and sdist to PyPI. To copy an existing image to another tag, use `skopeo copy --all --preserve-digests docker://REGISTRY/IMAGE@sha256:DIGEST docker://REGISTRY/IMAGE:TAG` and compare the raw index SHA-256. A changed image requires a fresh build and checks.
