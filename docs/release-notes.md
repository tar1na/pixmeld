# PixMeld 0.5.0

The MCP server's tools now follow one naming pattern, and there are two new ones: `run_batch` runs a recipe on many images in one call, and `inspect_image` reads an image's size and shows a preview. Three tools have new names, so saved prompts and permission rules that name an old one need updating. The HTTP API, recipes, outputs and on-disk data are unchanged from 0.4.0.

## Changes in 0.5.0

- Three MCP tools are renamed so that every tool is a verb and a noun: `render` is now `run_recipe`, `server_status` is `get_status` and `recipe_schema` is `get_recipe_schema`. `run_task` keeps its name. The old names are gone. Agents list the tools when they connect, so only saved prompts and permission rules that name a tool need changing.
- `run_batch` runs one recipe on up to 50 images and saves each result in a folder under its input's name. An image that fails is reported with its error and the others are still saved. It reads only the files the agent lists and follows the rules of the other tools: images and PDFs only, no symlinks, and no overwriting unless asked, and it never replaces a source file. Clients that ask for progress get it after each image.
- `inspect_image` returns an image's format, width, height, alpha channel, frame count and byte size with a small preview, without contacting a server. Width and height are given after EXIF rotation, so they match what crop expects.
- Each tool's description now says when to use it instead of the others, what it writes and what it returns. See [Using PixMeld from AI agents](https://github.com/tar1na/pixmeld/blob/main/docs/mcp.md#tools).

# PixMeld 0.4.0

PixMeld no longer uses libvips. Resizing, local contrast and encoding now run on Pillow, NumPy and SciPy, so every package PixMeld installs has a prebuilt wheel and installs need no native image library. The HTTP API, recipes and on-disk data are unchanged, but output files are not byte-identical to 0.3.x.

## Changes in 0.4.0

- Outputs look the same but are not byte-identical. Across the example recipes and resize cases, pixels differ from 0.3.3 by one or two levels out of 255 on average, and transparency is unchanged. Enlarged images now line up exactly with the source pixels, where libvips shifted them by half a source pixel, so enlarged edges differ more.
- `local_contrast` equalizes lightness in 32-pixel windows blended between tile corners, where libvips used a sliding 31-pixel window. It takes about twice as long: 135 ms instead of 72 ms for `detail.v1` on a 960 × 640 photo.
- PNG files of photos and cutouts are 12 to 29% smaller. PNG files of flat graphics such as logos are 20 to 32% larger, because Pillow filters each row before compressing and libvips did not. Large PNGs encode more slowly: a 3000 × 3000 PNG takes about 1.4 s instead of 0.7 s on one thread. The logo cutout benchmark is unchanged at about 45 ms.
- A plain resize of a JPEG takes about 20 ms longer, for example 36 ms instead of 16 ms on one thread for a 1200 × 800 photo to 640 pixels wide, because libvips decoded and resized in one pass. The JPEG decoder still scales large photos down by up to 8× before resizing.
- Growing or shrinking a mask (`shrink` on a cutout, `spread` on a shadow) works on images smaller than the filter, which libvips refused.
- The dependency on `pyvips[binary]` and its bundled libvips is gone, so every package PixMeld installs has a prebuilt wheel.

# PixMeld 0.3.3

This release makes PixMeld one install for AI agents and lists it in MCP directories. AI cutouts and the MCP server are now part of the default install, so `uv tool install pixmeld` or `uvx pixmeld mcp --local` is all an agent needs. The HTTP API, recipes and on-disk data are unchanged from 0.3.0.

## Changes in 0.3.3

- onnxruntime and the MCP SDK are default dependencies, so `pixmeld` installs with AI cutouts and `pixmeld mcp` without extras. The `ai` and `mcp` extras still exist, so `pixmeld[ai,mcp]` keeps working. onnxruntime has no wheel for Intel Macs on Python 3.14, so it is left out there; use Python 3.12 or 3.13 for AI cutouts on an Intel Mac.
- PixMeld is published to the [MCP Registry](https://registry.modelcontextprotocol.io) as `io.github.tar1na/pixmeld` on each release, from `server.json`.
- A Claude Code plugin runs PixMeld's MCP server in local mode with `uvx`: `/plugin marketplace add tar1na/pixmeld`, then `/plugin install pixmeld@pixmeld`. The repository also has a `glama.json` for its Glama listing.

## Changes in 0.3.2

PixMeld 0.3.2 lets AI agents use PixMeld without a server and adds Windows. `pixmeld mcp --local` runs the image engine inside the MCP process for Claude, Codex, Grok Build and other MCP clients, and PixMeld now installs and runs on Windows as well as macOS and Linux with `uv tool install "pixmeld[ai,mcp]"`, no Docker needed. The HTTP API, recipes and on-disk data are unchanged from 0.3.0. Version 0.3.1 was tagged but never published: its release checks stopped before any image or package was built, because the upgrade rehearsal expected optional models that CI does not fetch.

- `pixmeld mcp --local` lets Claude, Codex, Grok Build and other MCP clients use PixMeld without a server: it runs the image engine in the MCP process, downloads each model the first time a task needs it to `~/.pixmeld/models` (or under `PIXMELD_DATA`) and checks it against its pinned SHA-256. Calls run one at a time, and download progress goes to stderr so the MCP conversation stays clean.
- PixMeld installs and runs on Windows without Docker: `uv tool install "pixmeld[ai,mcp]"`, then `pixmeld model fetch` and `pixmeld serve` or `pixmeld mcp --local`. Model downloads no longer rename a file that is still open, which Windows refused, and model files are verified by size and modification time on Windows, where a path and an open file report other fields differently. A new CI job checks these steps on Windows and macOS.

## Changes in 0.3.0

- Portraits default to a new `portrait` model, ormbg (176 MB, Apache-2.0). With edge refinement it reached a mean IoU of .995 and boundary F1 of .985 on the three people in the [portrait comparison](https://github.com/tar1na/pixmeld/blob/main/bench/quality-report.md), against .921 and .846 for `fast`, and it removed the flag behind a speaker. MODNet is available as the faster `portrait-fast`. These models only know people, so `remove-background.v1` and other cutouts keep `fast`, and a `portrait.v1` cutout that names a model keeps it. `pixmeld model fetch` with no profile now downloads `fast` and `portrait`, and `PIXMELD_REQUIRED_MODELS` accepts every profile.
- AI cutouts refine their edges by default: alpha in a narrow band around the model's edge is re-estimated from the photo with closed-form matting, which cut the alpha error along the outline by a third for `fast`. It adds about a second per megapixel; `refine_edges: false` turns it off.
- `precise: true` on an AI cutout lets SAM 2.1 tiny redraw the object inside the model's box, which drops clutter around products. It is off by default, takes a few seconds more per image and needs `pixmeld model fetch precise`.
- Chroma cutouts, which logos use by default, handle anti-aliased outer edges better. Edge alpha is estimated from the blend between the background and the nearby logo color, and edge pixels take the logo color, so a logo cut from white no longer keeps a pale outline on a dark page. On a set of 76 generated logos with known transparency, the alpha error along edges fell by about a third and the fringe error by about 40%; colors away from the edge are unchanged. A 5-megapixel cutout takes about 30% longer.

## Changes in 0.2.4

- `pixmeld mcp` is an MCP server for AI agents such as Claude Code, Claude Desktop and Cursor. Its tools run named tasks and recipes on local image files through a PixMeld server and return the saved file with a preview. It only reads images and PDFs and only writes image files, never through a symlink, and never over an existing file unless asked. Install it with the new `mcp` extra, for example `claude mcp add pixmeld -- uvx --from "pixmeld[mcp]" pixmeld mcp`; see [Using PixMeld from AI agents](https://github.com/tar1na/pixmeld/blob/main/docs/mcp.md).

## Changes in 0.2.3

- The image is published for Linux arm64 as well as x86-64, as one multi-platform index. Each platform's image is built and tested natively, including the upgrade rehearsal, and both are pulled back and smoke-tested after publishing.
- PixMeld is published on [PyPI](https://pypi.org/project/pixmeld/) as `pixmeld`; install it with `pipx install "pixmeld[ai]"`. CI tests the wheel with the `ai` extra on macOS with Apple silicon, including a background removal.
- The deployment kit has a dependency inventory for each platform, and each release attaches a rehearsal result for each platform.

## Changes in 0.2.2

- The image runs Python 3.14 on Debian 13 (`python:3.14-slim-trixie`) instead of Python 3.11 on Debian 12. PixMeld now supports Python 3.12 to 3.14 and no longer 3.11.
- Current package releases: numpy 2.5.5, SciPy 1.18.1, FastAPI 0.168.0 and ONNX Runtime 1.32.0. Builds use uv 0.13.15.
- PyMuPDF stays on 1.28.2, the newest 1.x release. PyMuPDF 2 bundles document-layout models and makes ONNX Runtime mandatory, which would roughly double its installed size (about 60 MB more) for first-page PDF rendering that 1.28 already does.
- The README leads with a speaker-card and sponsor-logo demo made by [scripts/batch_demo.py](https://github.com/tar1na/pixmeld/blob/main/scripts/batch_demo.py), with its timings, and the recipes behind it are in [examples](https://github.com/tar1na/pixmeld/tree/main/examples). Recipe and HTTP API details moved to [docs/usage.md](https://github.com/tar1na/pixmeld/blob/main/docs/usage.md).

## Changes in 0.2.1

- The image uses numpy 2.4.6 (0.2.0 shipped 2.2.6). The package now accepts numpy below 2.5.
- A complete [HTTP API reference](https://github.com/tar1na/pixmeld/blob/main/docs/api.md), generated from the OpenAPI schema, and the schema itself as [openapi.json](https://github.com/tar1na/pixmeld/blob/main/docs/openapi.json).
- The [README](https://github.com/tar1na/pixmeld#readme) has a new logo, before-and-after examples for each kind of task with the requests that made them, and step-by-step setup on an Ubuntu server with API keys.
- The docs state that PNG output keeps an alpha channel even for opaque inputs.

## Changes in the 0.2 series

- Named image endpoints, full-model portraits, parity recipes and a typed HTTP contract with a generated TypeScript client check.
- Secret-file authentication (`PIXMELD_API_KEYS_FILE`, `PIXMELD_REQUIRE_AUTH`), shared-server preflight checks, standalone digest-pinned Compose files with a 3 GiB default memory limit, and a tested HTTPS proxy.
- Reusing an idempotency key after expiry creates a fresh job, including before the cleanup loop runs. Concurrent submissions with the same key and payload converge on one job.
- An optional public HTTPS asset fetch gets one 15-second wall-clock budget for DNS, connection, redirects and body. A short-lived helper can be terminated even if the operating system resolver stalls. A request using both a source URL and a background URL fetches two assets; each has its own budget.
- Readiness retains the existing boolean model flags and adds model_files with presence, verified checksum, diagnostic and repair command for each profile. Missing or corrupt weights disable that profile; ordinary image transforms remain available. Running AI jobs check the same verified file identity before using a cached session.
- The wheel and revision-stamped container return the exact source archive link at /source. Operators of a fork or a modified deployment set PIXMELD_SOURCE_URL to a location accessible to their users.
- The image is published at ghcr.io/tar1na/pixmeld with the release version as its tag, and each GitHub release attaches the tested files listed below.

## Upgrade and rollback

0.2.4 uses the same on-disk schema as 0.2.3, 0.2.2, 0.2.1, 0.2.0 and the 0.2.0rc2 through 0.2.0rc4 candidates.

1. Drain callers, stop PixMeld and back up the **whole data volume**, including the SQLite database, artifacts and models. Keep the prior Compose file and its configuration. Pilot installs keep their rc4 files in [deploy/pilot](https://github.com/tar1na/pixmeld/tree/main/deploy/pilot).
2. Replace the Compose file with the release file of the same name, so the project and volume names stay the same. Start it against the volume. Check /ready and model_files, download a known result, retry its idempotency key, let queued jobs finish and run a portrait. Use the same API keys across the upgrade.
3. For rollback, stop 0.2.4 and start the prior file against a **separate restore of the pre-upgrade backup**. Jobs submitted after that backup are present only on the 0.2.4 volume. Retain that volume for recovery.

The release check builds the 0.2.3 release revision and the candidate on each platform, freezes a 0.2.3 worker to leave a real job queued, stops and snapshots the volume, starts the candidate, runs inference, and restores 0.2.3 from the snapshot. It compares result checksums, job IDs and authentication on both paths. Each release attaches the rehearsal result for its exact commit.

## Release files and verification

Each release attaches the tested wheel, source distribution, exact Git source archive, these notes, the rehearsal evidence for each platform, the deployment kit and SHA256SUMS. Run `sha256sum -c SHA256SUMS` in the directory holding the downloaded files. image.txt names the immutable registry digest; the version tag resolves to the same index. See [the deployment guide](https://github.com/tar1na/pixmeld/blob/main/deploy/README.md) to inspect the SBOM and provenance attestations.

## Publishing a release (maintainers)

Update the version in pyproject.toml, run `uv lock`, regenerate the API reference with `python scripts/api_docs.py`, and update these notes. After CI passes on main, push the tag `v` + version on that commit. The tag run builds and tests the image on amd64 and arm64, rehearses the upgrade on both, merges the two tested images into one index, publishes it under the version tag and `sha-<commit>`, smoke-tests both deployment files from the registry on both platforms, and creates a **draft** release with the files attached. Review the draft and publish it. Publishing runs the Publish to PyPI workflow, which uploads the release's wheel and sdist after checking them against SHA256SUMS. A PyPI version can never be replaced, so review the draft before publishing. A changed image requires a new tag and a fresh run.
