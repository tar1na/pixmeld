<h1 align="center"><img src="docs/images/pixmeld-lockup.svg" alt="PixMeld" width="420"></h1>

<p align="center"><strong>A self-hosted image API for edits you make over and over.</strong></p>

<!-- mcp-name: io.github.tar1na/pixmeld -->

<p align="center"><a href="https://pixmeld.net">pixmeld.net</a> · <a href="https://pixmeld.net/#try">Try it online</a></p>

<p align="center">
  <a href="https://glama.ai/mcp/servers/tar1na/pixmeld"><img src="https://glama.ai/mcp/servers/tar1na/pixmeld/badges/score.svg" alt="Glama MCP server"></a>
  <a href="https://github.com/tar1na/pixmeld/actions/workflows/check.yml?query=branch%3Amain"><img src="https://github.com/tar1na/pixmeld/actions/workflows/check.yml/badge.svg?branch=main" alt="Build status"></a>
  <a href="https://pypi.org/project/pixmeld/"><img src="https://img.shields.io/pypi/v/pixmeld" alt="PyPI version"></a>
  <a href="https://pypi.org/project/pixmeld/"><img src="https://img.shields.io/pypi/pyversions/pixmeld" alt="Supported Python versions"></a>
  <a href="https://pypi.org/project/pixmeld/"><img src="https://img.shields.io/pypi/dm/pixmeld" alt="PyPI downloads per month"></a>
  <a href="https://github.com/tar1na/pixmeld/releases/latest"><img src="https://img.shields.io/github/v/release/tar1na/pixmeld" alt="GitHub release"></a>
  <a href="https://github.com/tar1na/pixmeld/pkgs/container/pixmeld"><img src="https://img.shields.io/badge/Docker-ghcr.io-2496ED?logo=docker&amp;logoColor=white" alt="Docker image on ghcr.io"></a>
  <a href="https://github.com/tar1na/pixmeld/blob/main/LICENSE"><img src="https://img.shields.io/pypi/l/pixmeld" alt="License"></a>
  <a href="https://github.com/tar1na/pixmeld/commits/main"><img src="https://img.shields.io/github/last-commit/tar1na/pixmeld" alt="Last commit"></a>
  <a href="https://github.com/tar1na/pixmeld/blob/main/CONTRIBUTING.md"><img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs welcome"></a>
</p>

<p align="center">
  <a href="https://github.com/tar1na/pixmeld/blob/main/docs/mcp.md#claude-code"><img src="https://img.shields.io/badge/Claude-Code%20%C2%B7%20Desktop-D97757" alt="Works with Claude Code and Claude Desktop"></a>
  <a href="https://github.com/tar1na/pixmeld/blob/main/docs/mcp.md#codex"><img src="https://img.shields.io/badge/Codex-CLI-000000" alt="Works with Codex CLI"></a>
  <a href="https://github.com/tar1na/pixmeld/blob/main/docs/mcp.md#grok-build"><img src="https://img.shields.io/badge/Grok_Build-CLI-000000" alt="Works with Grok Build"></a>
</p>

I organize conferences, and I’ve learned that “please send a headshot” leaves a lot of room for interpretation. One speaker sends a studio portrait. Another sends a photo from their last talk, microphone and all.

Then, just as the speaker page is ready, someone asks, “Can you use this one instead?”

With PixMeld, I save the image size, headroom and shadow settings in a JSON recipe. When a replacement photo arrives, I send it to the API with that recipe and the event backdrop. I get back a portrait that fits the rest of the lineup.

PixMeld runs on your own machine as a Docker container or Python package. AI coding agents such as Claude Code, Codex and Grok Build can also run it locally [as an MCP tool](#from-an-ai-agent-mcp), without a server. Background removal runs on the CPU and works offline after a one-time model download.

In a [comparison with similar self-hosted tools](#compared-with-similar-tools), PixMeld was the most accurate and the fastest on logos. Its edge error and its color halo on a new background were both 39% lower than those of the next best tool, and it took less than half the time (47 ms against 103 ms per logo). On portraits, it matched the most accurate model tested, rembg's birefnet-portrait, on IoU (.995) in an eighth of the time. Its boundary F1 was 18% higher than that of rembg's default model. Of the models whose licenses allow commercial use, PixMeld's was the most accurate.

[Quick start](#quick-start) · [Try the speaker example](#try-the-speaker-example) · [API reference](docs/api.md) · [Every operation](https://tar1na.github.io/pixmeld/) · [More examples](#more-examples)

## Two speaker photos, one recipe

<img src="docs/images/demo/speakers-before.jpg" alt="A speaker holding a microphone on stage and a speaker posing in a studio" width="640">

Here’s what the [same recipe](examples/speaker-card.json) gives you with both photos.

<img src="docs/images/demo/speakers-after.webp" alt="The two speakers appear against the same blue backdrop with similar headroom" width="640">

PixMeld returns an 800 × 1000 WebP for each speaker. The [demo script](scripts/batch_demo.py) puts them side by side and adds the names and titles. The sample photos and logos in this README are AI-generated. The people and companies are fictional.

The microphone and badge are still there. PixMeld uses a local model to separate the speaker from the background, then adjusts the contrast and adds the event backdrop. It keeps the person’s face from the original photo.

Both photos show the speaker from the waist up. PixMeld frames the whole cutout, so a close-up and a full-length shot will give you very different face sizes. In an earlier test with a café photo, the cutout included part of the guest standing behind the speaker.

## Four sponsor logos on light and dark backgrounds

Sometimes the only logo you have is the one at the bottom of an email. It looks fine there. Put it on a dark page and suddenly there’s a white rectangle around it.

<img src="docs/images/demo/logos-before.jpg" alt="Four logos on white, cream, gray and brown backgrounds" width="640">

The demo processes each logo twice, once for the [light page](examples/sponsor-light.json) and once for the [dark page](examples/sponsor-dark.json). Each recipe removes the background, trims the margins and centers the logo on a 480 × 240 tile.

<img src="docs/images/demo/logos-after.webp" alt="The four sponsor logos in charcoal on white and in white on navy" width="640">

Look at the pear logo on the right. It fits the same tile as the others but looks smaller. If I were putting these on a sponsor page, I’d make that one a little bigger by eye.

<details>
<summary>See the recipe for a light page</summary>

```json
{
  "version": 1,
  "operations": [
    {"op": "logo.v1", "color": "#1f2328", "cutout": {"tolerance": 110}},
    {"op": "canvas", "width": 480, "height": 240, "margin": 48, "background": "#ffffff"}
  ],
  "output": {"format": "png"}
}
```

A tolerance of 110 helps remove the grain of the paper. If pale details disappear from the logo, try a lower value.

</details>

### How long did it take?

The demo sends eleven requests: the two speaker cards, the mug from the [product example](#more-examples) and the eight sponsor tiles. I ran it twice on a Mac with an Intel Core i9-9880H and 32 GiB of RAM, once with the default portrait model and once with the faster one. The server processed the requests one at a time, and the first request for each model includes loading it.

| Output | Requests | Default portrait model (ormbg) | `portrait-fast` (MODNet) |
|---|---:|---:|---:|
| First speaker portrait | 1 | 7.76 s | 3.70 s |
| Second speaker portrait | 1 | 6.06 s | 2.79 s |
| Product cutout | 1 | 1.56 s | 1.53 s |
| Sponsor logos on two backgrounds | 8 | 0.10–0.19 s | 0.09–0.18 s |
| All eleven requests | 11 | **16.56 s** | **9.23 s** |

Both runs used a source checkout of 0.3.0 on macOS 15 with Python 3.13.13, and both include edge refinement. The product cutout uses the `fast` U²-Net model in both runs, so only the portraits change. The times cover the API calls only. Peak memory across the server processes was about 1.7 GiB with the default portrait model and 1.2 GiB with `portrait-fast`; shared memory can count more than once in those figures. Full results: [default](docs/images/demo/run.json) and [portrait-fast](docs/images/demo/run-fast.json). To repeat the demo, [run from a checkout](CONTRIBUTING.md#run-from-a-checkout), fetch the default models and `portrait-fast`, and use [the demo script](scripts/batch_demo.py); add `--portrait-model portrait-fast --timings-only` for the faster run.

## More examples

The [example script](scripts/readme_examples.py) reproduces these results, and the [operation explorer](https://tar1na.github.io/pixmeld/) shows every other step. The checkerboard shows transparent areas. Expand an example for the request that produced it.

<details>
<summary>Use a solid color or your own background for a staff photo</summary>

The same portrait works against a plain color or a photo. Here the recipe softens the terrace in the background and adds a small shadow behind the subject. Both images use the portrait model, the default for portraits since 0.3.0.

<table>
<tr>
<td align="center">Before<br><img src="docs/images/examples/portrait-before.jpg" alt="A smiling woman in a navy blazer in a busy open-plan office" width="300"></td>
<td align="center">Uploaded background<br><img src="docs/images/examples/portrait-background.jpg" alt="A sunny rooftop terrace with olive trees and a city skyline" width="300"></td>
</tr>
<tr>
<td align="center">On a brand color<br><img src="docs/images/examples/portrait-after.webp" alt="The same woman on a plain light blue background with a soft shadow" width="300"></td>
<td align="center">On the new background<br><img src="docs/images/examples/portrait-new-background.webp" alt="The same woman standing in front of the blurred rooftop terrace" width="300"></td>
</tr>
</table>

```sh
# On a brand color
curl --fail-with-body -sS http://localhost:8000/v1/images/portrait \
  -F file=@headshot.jpg \
  -F 'options={"layout":{"width":800,"height":960,"background":"#dce4ef","headroom":0.08,"fill_below_headroom":true,"shadow":true}}' -o portrait.png

# On an uploaded background
curl --fail-with-body -sS http://localhost:8000/v1/images/portrait \
  -F file=@headshot.jpg -F background=@terrace.jpg \
  -F 'options={"layout":{"width":800,"height":960,"background_asset":"background","background_blur":6,"headroom":0.08,"fill_below_headroom":true,"shadow":true}}' -o portrait-terrace.png
```

</details>

<details>
<summary>Turn a scanned logo into a transparent PNG</summary>

The first request removes the paper and adds 24 pixels of transparent space around the logo. The other two center the lettering on a square canvas.

<table>
<tr>
<td align="center">Before<br><img src="docs/images/examples/logo-before.jpg" alt="A teal bakery logo printed on off-white paper with wide margins" width="300"></td>
<td align="center">Transparent<br><img src="docs/images/examples/logo-after.webp" alt="The teal logo alone on a transparent background" width="300"></td>
</tr>
<tr>
<td align="center">Black on white<br><img src="docs/images/examples/logo-black-on-white.webp" alt="The logo in black, centered on a white square" width="300"></td>
<td align="center">White on black<br><img src="docs/images/examples/logo-white-on-black.webp" alt="The logo in white, centered on a black square" width="300"></td>
</tr>
</table>

```sh
# Transparent
curl --fail-with-body -sS http://localhost:8000/v1/images/logo \
  -F file=@logo-scan.jpg -F 'options={"cutout":{"tolerance":110},"padding":24}' -o logo.png

# Black on white
curl --fail-with-body -sS http://localhost:8000/v1/render \
  -F file=@logo-scan.jpg \
  -F 'recipe={"version":1,"operations":[{"op":"logo.v1","color":"#000000","cutout":{"tolerance":110}},{"op":"canvas","width":800,"height":800,"margin":120,"background":"#ffffff"}]}' \
  -o logo-black-on-white.png

# White on black
curl --fail-with-body -sS http://localhost:8000/v1/render \
  -F file=@logo-scan.jpg \
  -F 'recipe={"version":1,"operations":[{"op":"logo.v1","color":"#ffffff","cutout":{"tolerance":110}},{"op":"canvas","width":800,"height":800,"margin":120,"background":"#000000"}]}' \
  -o logo-white-on-black.png
```

</details>

<details>
<summary>Make two edits of the same harbor photo</summary>

The color version brightens the waterfront and brings out detail in the buildings. The black-and-white version uses more contrast to separate the sky from the town.

<table>
<tr>
<td align="center" colspan="2">Before<br><img src="docs/images/examples/photo-before.jpg" alt="A hazy, dim photo of a harbour town at dusk" width="400"></td>
</tr>
<tr>
<td align="center">Color<br><img src="docs/images/examples/photo-after.webp" alt="The same harbour, brighter and more colorful" width="300"></td>
<td align="center">Black and white<br><img src="docs/images/examples/photo-grayscale.webp" alt="The same harbour in black and white, from deep black shadows to a bright sky" width="300"></td>
</tr>
</table>

```sh
# Color
curl --fail-with-body -sS http://localhost:8000/v1/render \
  -F file=@harbour.jpg \
  -F 'recipe={"version":1,"operations":[{"op":"adjust","lighten":0.06,"contrast":1.2,"saturation":1.25},{"op":"effect","kind":"local_contrast"},{"op":"effect","kind":"sharpen","radius":1}],"output":{"format":"jpeg","quality":90}}' \
  -o harbour-edited.jpg

# Black and white
curl --fail-with-body -sS http://localhost:8000/v1/render \
  -F file=@harbour.jpg \
  -F 'recipe={"version":1,"operations":[{"op":"effect","kind":"local_contrast"},{"op":"effect","kind":"grayscale"},{"op":"effect","kind":"autocontrast"},{"op":"adjust","contrast":1.15},{"op":"effect","kind":"sharpen","radius":1}],"output":{"format":"jpeg","quality":90}}' \
  -o harbour-bw.jpg
```

</details>

<details>
<summary>Restore a faded print, remove specks or trace an outline</summary>

Autocontrast corrects the color cast in the lighthouse print. The cat photo has artificial specks so you can see what the denoise filter removes. The last example traces the edges of a bicycle.

<table>
<tr><th colspan="2">Autocontrast</th></tr>
<tr>
<td align="center"><img src="docs/images/examples/autocontrast-before.jpg" alt="A faded, yellowed photo of a lighthouse on a rocky coast" width="300"></td>
<td align="center"><img src="docs/images/examples/autocontrast-after.webp" alt="The same lighthouse with a blue sea and dark rocks restored" width="300"></td>
</tr>
<tr><th colspan="2">Denoise</th></tr>
<tr>
<td align="center"><img src="docs/images/examples/denoise-before.jpg" alt="A tabby cat on a windowsill, covered in black and white specks" width="300"></td>
<td align="center"><img src="docs/images/examples/denoise-after.webp" alt="The same cat with the specks removed" width="300"></td>
</tr>
<tr><th colspan="2">Outline</th></tr>
<tr>
<td align="center"><img src="docs/images/examples/outline-before.jpg" alt="A red bicycle with a wicker basket against a white wall" width="300"></td>
<td align="center"><img src="docs/images/examples/outline-after.webp" alt="The bicycle as glowing outlines on black" width="300"></td>
</tr>
</table>

```sh
curl --fail-with-body -sS http://localhost:8000/v1/images/effect \
  -F file=@lighthouse.jpg -F 'options={"kind":"autocontrast"}' -o lighthouse.png

curl --fail-with-body -sS http://localhost:8000/v1/images/effect \
  -F file=@cat.jpg -F 'options={"kind":"denoise"}' -o cat.png

curl --fail-with-body -sS http://localhost:8000/v1/images/enhance \
  -F file=@bicycle.jpg -F 'options={"style":"outline"}' -o bicycle-outline.png
```

</details>

<details>
<summary>Cut out a product</summary>

The `fast` model finds the mug. PixMeld removes the rest of the kitchen and crops the result around the mug. Since 0.3.0, `"cutout":{"precise":true}` lets SAM 2.1 redraw the object inside the model's box, which drops clutter such as a desk under headphones; it takes a few seconds more and needs `pixmeld model fetch precise`.

| Before | After |
|:---:|:---:|
| <img src="docs/images/examples/product-before.jpg" alt="A green mug with a wooden handle on a cluttered kitchen counter" width="300"> | <img src="docs/images/examples/product-after.webp" alt="The mug alone on a transparent background" width="300"> |

```sh
curl --fail-with-body -sS http://localhost:8000/v1/images/remove-background \
  -F file=@mug.jpg -o mug.png
```

</details>

## Quick start

### Docker

For a Linux server (x86-64 or arm64), use Docker Engine and Docker Compose 2.23.1 or later. The release includes a prebuilt image. On a Mac or a Windows PC you don't need Docker: [install with uv](#without-docker-mac-windows-and-linux) instead.

```sh
mkdir pixmeld && cd pixmeld
curl -fsSLO https://github.com/tar1na/pixmeld/releases/latest/download/compose.yaml
docker compose up -d --wait
docker compose exec pixmeld pixmeld model fetch
```

The server listens on `localhost:8000`. The last command downloads the default models once and verifies their checksums: a small U²-Net for products and other objects and ormbg for portraits (about 180 MB together). You can skip it for tasks like resizing or converting files.

To cut out a product, put a photo called `photo.jpg` in the current directory and run this command.

```sh
curl --fail-with-body -sS http://localhost:8000/v1/images/remove-background \
  -F file=@photo.jpg -o result.png
```

Open `result.png` to see the cutout on a transparent background. You can also try the endpoints in the interactive API docs at `http://localhost:8000/docs`.

### Without Docker (Mac, Windows and Linux)

[uv](https://docs.astral.sh/uv/) installs PixMeld together with the Python it needs, so nothing else has to be installed first.

On a Mac or Linux, in Terminal:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
uv tool install --python 3.13 pixmeld
```

On Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv tool install --python 3.13 pixmeld
```

Open a new terminal so the `pixmeld` command is found. To use PixMeld from Claude, Codex or Grok Build, [connect your agent](#from-an-ai-agent-mcp); it needs no server. To run the HTTP server, fetch the default models once and start it:

```sh
pixmeld model fetch
pixmeld serve
```

The server stores jobs, results and models in `.pixmeld` in the current directory. Set `PIXMELD_DATA` to change that location. `pipx install pixmeld` works too, with Python 3.12 to 3.14 (3.12 or 3.13 for AI cutouts on an Intel Mac). CI checks these steps on Windows and on macOS with Apple silicon.

### From an AI agent (MCP)

With PixMeld [installed with uv](#without-docker-mac-windows-and-linux), Claude, Codex and Grok Build can use it directly. `pixmeld mcp --local` runs over stdio and processes images on your machine, without a server. The first time a task needs a model, it downloads it to `~/.pixmeld/models` and checks its checksum.

Claude Code:

```sh
claude mcp add pixmeld -- pixmeld mcp --local
```

Or add the PixMeld plugin, which needs only [uv](https://docs.astral.sh/uv/) and starts PixMeld with `uvx`:

```
/plugin marketplace add tar1na/pixmeld
/plugin install pixmeld@pixmeld
```

Codex:

```sh
codex mcp add pixmeld -- pixmeld mcp --local
```

Grok Build:

```sh
grok mcp add pixmeld -- pixmeld mcp --local
```

For Claude Desktop and other apps configured with a JSON file, or to use a shared PixMeld server instead, see [Using PixMeld from AI agents](docs/mcp.md). Then ask the agent, for example, to cut out the product photos in a folder and save transparent PNGs in a new folder.

### Try the speaker example

The speaker recipe uses the portrait model that the quick start already fetched. With the server running, download the two example photos, the backdrop and the recipe. The loop sends one request per photo.

```sh
base=https://raw.githubusercontent.com/tar1na/pixmeld/v0.5.0
mkdir -p speakers cards
curl -fsSL "$base/examples/speaker-card.json" -o speaker-card.json
curl -fsSL "$base/docs/images/demo/backdrop.jpg" -o backdrop.jpg
for name in speaker-stage speaker-studio; do
  curl -fsSL "$base/docs/images/demo/$name.jpg" -o "speakers/$name.jpg"
done

for photo in speakers/*.jpg; do
  curl --fail-with-body -sS http://localhost:8000/v1/render \
    -F file=@"$photo" -F background=@backdrop.jpg \
    -F 'recipe=<speaker-card.json' -o "cards/$(basename "$photo" .jpg).webp"
done
```

Open `cards/` to see the portraits. To try your own lineup, put your JPGs in `speakers/`, replace `backdrop.jpg` and run the second loop again.

<details>
<summary>How the speaker recipe works</summary>

The recipe cuts out the speaker and leaves 8% of the image height above their head. It adjusts local contrast to bring out detail in the shadows, then places the cutout over a blurred, darkened copy of the [event backdrop](docs/images/demo/backdrop.jpg).

<img src="docs/images/demo/backdrop.jpg" alt="The event backdrop before the recipe darkens and blurs it" width="240">

If you see a thin line of the old background around the hair, try adjusting `shrink` and `black` in the [recipe](examples/speaker-card.json). Check the result against both light and dark colors.

</details>

## Using PixMeld in an application

For a single edit, send a file to a [named endpoint](docs/image-endpoints.md). For several edits, send the file and a JSON recipe to `/v1/render`. PixMeld applies the steps in order and encodes the result once.

<img src="docs/images/recipe-pipeline.svg" alt="A recipe decodes the image once, runs its steps on the pixels in memory and encodes the result once. Steps you can add: resize, crop, rotate, flip, pad, trim, cutout, remove-background.v1, close_mask, adjust, tint, effect, enhance.v1, canvas, portrait.v1 and logo.v1." width="880">

Adding steps doesn't add compression, because every step works on the decoded pixels. The only lossy moment is the final encode, and only if you choose JPEG, lossy WebP or GIF. The [recipe reference](docs/api.md#recipe) lists each step's options.

For example, this request fits a photo inside a 640 × 640 box and saves it as WebP.

```sh
curl --fail-with-body -sS http://localhost:8000/v1/render -F file=@photo.jpg \
  -F 'recipe={"version":1,"operations":[{"op":"resize","width":640,"height":640}],"output":{"format":"webp","quality":85}}' \
  -o photo.webp
```

- **Background jobs.** Send longer tasks to `/v1/jobs` and collect the result later. Use the same `Idempotency-Key` and payload to retry a request while the job is still available. Results expire after 24 hours by default.
- **Separate workers.** A thumbnail can finish while the model is still cutting out a portrait.
- **File formats.** PixMeld reads JPEG, PNG, GIF, WebP, BMP, TIFF and PDF. It writes PNG, JPEG, WebP and GIF. It can preview the first page of a PDF and preserve frame timing when exporting an animated GIF.
- **Shared servers.** The default Compose file listens on localhost. For access from other machines, follow the [HTTPS and API key setup](deploy/README.md#shared-https-server).

## Benchmarks

In an earlier test on the same Intel Mac, the median time for an AI portrait was **663 ms** with the fast model and **1,452 ms** with the quality model. These were warm requests on version 0.2.0rc1. The [benchmark report](bench/README.md) includes the full timings, memory use and instructions for measuring your own setup.

Choosing a model? Check the [four-portrait comparison](bench/quality-report.md). On the three people in it, the portrait model (ormbg) traced the outline best and dropped the flag behind a speaker; it is the default for portraits since 0.3.0, with MODNet as the faster `portrait-fast`. Both only know people, so products and other objects stay on the fast U²-Net model. Try them on the kinds of images you expect to receive.

### Compared with similar tools

I ran PixMeld against rembg 2.0.92, bgone 0.6.0 and pixel on the same inputs, each with its own released code on one CPU thread of the same Intel Mac. The portrait scores are the means over the three people in the comparison above. The logos were generated, so their true transparency is known: 76 images on solid colors, as JPEGs and as paper scans. The [comparison report](bench/tools-report.md) has the method, the results by input and the commands to repeat it.

| Portraits | IoU | Boundary F1 | Time per photo | Model file |
|---|---:|---:|---:|---:|
| PixMeld portrait | .995 | .985 | 4.5 s | 176 MB |
| PixMeld portrait-fast | .984 | .935 | 1.8 s | 26 MB |
| PixMeld fast | .921 | .846 | 1.9 s | 4.6 MB |
| rembg u2net, its default | .895 | .835 | 1.20 s | 176 MB |
| rembg isnet-general-use | .994 | .971 | 3.35 s | 179 MB |
| rembg birefnet-portrait | .995 | .990 | 37 s | 973 MB |

The PixMeld rows are 0.3.0's AI cutout: the model's mask, then edge refinement, which adds about a second per photo. Its portrait cutout matched rembg's birefnet-portrait on IoU and came close on boundary F1, in an eighth of the time. PixMeld doesn't use birefnet-portrait or isnet-general-use, because their weights lack a clear license for commercial use; the report explains why.

| Logos | IoU | Edge error | Halo on a new background | Logo lost | Time per logo |
|---|---:|---:|---:|---:|---:|
| PixMeld | .955 | 14.2 | 4.8 | 0.2% | 47 ms |
| pixel, smooth mode | .890 | 23.4 | 7.9 | 0.8% | 103 ms |
| bgone with `--fg auto` | .852 | 26.7 | 14.9 | 6.2% | 114 ms |
| pixel, logo mode | .647 | 60.6 | 19.7 | 0.04% | 137 ms |

Edge error is the alpha error out of 255 along the outline. The halo column is the color error when the result is placed on light and dark backgrounds.

## Documentation

- [Operation explorer](https://tar1na.github.io/pixmeld/): every task and recipe step with a before and after, its request in curl, Python and MCP, and its options
- [Tasks, recipes and jobs](docs/usage.md) · [Image endpoints](docs/image-endpoints.md) · [HTTP API](docs/api.md) · [OpenAPI schema](docs/openapi.json)
- [Deploy PixMeld](deploy/README.md) · [Operations and scaling](docs/operations.md) · [Release notes and upgrades](docs/release-notes.md)
- [AI agents and MCP](docs/mcp.md) · [TypeScript client example](scripts/sdk-smoke/client.ts) · [Migration guide](docs/parity.md)
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Third-party notices](THIRD_PARTY.md)

Copyright © 2026 Teemu Arina. PixMeld is licensed under [AGPL-3.0-only](LICENSE).

Set `PIXMELD_SOURCE_URL` to a link where your users can download the corresponding source for the exact revision you run. PixMeld exposes the link at `/source`.
