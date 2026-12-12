<h1 align="center"><img src="docs/images/pixmeld-lockup.svg" alt="PixMeld" width="480"></h1>

<p align="center"><b>Automate repetitive image editing on your own server.</b></p>

Remove backgrounds, prepare logos, generate branded portraits, enhance photos and process images through a simple HTTP API. Combine operations into reusable JSON recipes. No GPU required. No per-image fees. No external image processing services: after a one-time model download, background removal runs entirely on your server.

Speaker photos stay real photos. PixMeld cuts out and adjusts the original pixels instead of redrawing the image with a generative model, so the results have no AI-image fingerprints, such as invisible watermarks or a synthetic look, and cost no tokens.

PixMeld runs as one Docker container on a Linux server, x86-64 or arm64, or as a Python package on Linux and macOS.

## See it work

The photos and logos below were made with an image-generation model. The people and companies are not real. [scripts/batch_demo.py](scripts/batch_demo.py) runs the whole demo against a real server and records the timings.

### Two speaker photos, one recipe

A conference gets speaker photos taken anywhere, such as a studio portrait and a snapshot from a spotlit stage. One recipe cuts each person out, evens out their tones and places them in front of the event's backdrop on cards of the same size, so the gallery looks like one photo session.

**Before:** two photos, and the event backdrop sent with each of them

<img src="docs/images/demo/speakers-before.jpg" alt="Two source photos: a woman with a microphone on a dark stage and a man in a suit in a grey studio" width="640">

<img src="docs/images/demo/backdrop.jpg" alt="An abstract indigo and teal backdrop with soft bokeh lights" width="200">

**After**

<img src="docs/images/demo/speakers-after.webp" alt="The same two people as matching speaker cards in front of a blurred indigo backdrop, each with a name and role below" width="640">

```json
{"version":1,"operations":[{"op":"portrait.v1","cutout":{"method":"ai","model":"quality","shrink":1,"black":0.15},"layout":{"width":800,"height":1000,"background":"#00000000","headroom":0.08,"fill_below_headroom":true}},{"op":"effect","kind":"local_contrast"},{"op":"canvas","width":800,"height":1000,"scale":1,"background_asset":"background","background_blur":16,"background_tint":"#101a3a80","shadow":{"color":"#05070f","opacity":0.3,"dx":0,"dy":6,"blur":50}}],"output":{"format":"webp","quality":90}}
```

```sh
# speaker-card.json holds the recipe above, backdrop.jpg is the event backdrop
for photo in speakers/*.jpg; do
  curl --fail-with-body -sS http://localhost:8000/v1/render \
    -F file=@"$photo" -F background=@backdrop.jpg \
    -F 'recipe=<speaker-card.json' -o "cards/$(basename "$photo" .jpg).webp"
done
```

The recipe has three steps. `portrait.v1` cuts the person out with the quality model and stands them on a transparent 800 × 1000 card, with the same space above every head and the body running off the bottom edge. Its `shrink` and `black` settings trim the thin outline where the old background shows through hair. Local contrast then lifts the shadows left by stage lighting. Last, a canvas lays the card over the backdrop, blurred and darkened, with a soft shadow behind the speaker.

Neither card needed a manual fix. The photos must show both shoulders: the card shows everything from the head down, so a photo cut off at the sides shows that cut. PixMeld does not detect faces, so the framing follows the photos; both of these are from the waist up. In an earlier test, a busy café photo kept part of the guest standing behind the speaker.

### Four sponsor logos, light and dark

Sponsors send an email-signature JPEG, a website screenshot or a scan of a printed flyer. The logo task keys out each background, trims the margins and recolors the logo, and a canvas centers it in a 480 × 240 tile: dark gray on white for a light page, white on dark navy for a dark one.

**Before**

<img src="docs/images/demo/logos-before.jpg" alt="Four source logos: a navy logo on white, a brown badge on cream paper, a teal logo on a grey web page and a green logo on kraft paper" width="640">

**After**

<img src="docs/images/demo/logos-after.webp" alt="The four logos in dark gray on white tiles, and again in white on dark navy tiles" width="640">

```json
{"version":1,"operations":[{"op":"logo.v1","color":"#1f2328","cutout":{"tolerance":110}},{"op":"canvas","width":480,"height":240,"margin":48,"background":"#ffffff"}],"output":{"format":"png"}}
```

The dark version uses `"color":"#ffffff"` and `"background":"#111827"` instead. All four logos came out clean on both backgrounds, with no manual fixes. The wide keying tolerance (110) also removes the grain of paper scans. It removes light details inside a logo as well, such as the propeller in the hexagon, which this logo's design leaves open anyway.

### How long it took

| Requests, one at a time | Count | Time per request |
|---|---:|---:|
| Speaker card, first request (loads the quality model) | 1 | 3.1 s |
| Second speaker card | 1 | 1.8 s |
| Sponsor tiles, light and dark | 8 | 0.09–0.15 s |

All 10 requests took 5.9 seconds. The server's processes together peaked at 1.6 GiB of memory, sampled every 100 ms; that sum can count shared memory more than once. This ran on a laptop with an 8-core Intel Core i9-9880H and 32 GiB of RAM under macOS 15, from a source checkout with default settings, not in the supported Linux container. The raw numbers are in [run.json](docs/images/demo/run.json).

## Quick start

You need a Linux machine, x86-64 or arm64, with Docker Engine and the Compose plugin 2.23.1 or later. Docker Desktop on a Mac with Apple silicon runs the same arm64 image, though the release tests don't cover that setup.

```sh
mkdir pixmeld && cd pixmeld
curl -fsSLO https://github.com/tar1na/pixmeld/releases/latest/download/compose.yaml
docker compose up -d --wait
docker compose exec pixmeld pixmeld model fetch fast
```

The Compose file pins the released image by its digest and serves PixMeld on port 8000 of localhost only. `model fetch` downloads the fast background-removal model once, checks its checksum and keeps it on the data volume. Resizing, recipes and other work without AI need no model.

Remove the background from a photo:

```sh
curl --fail-with-body -sS http://localhost:8000/v1/images/remove-background \
  -F file=@photo.jpg -o result.png
```

Or send a recipe, here to fit the photo inside 640 × 640 and save it as WebP:

```sh
curl --fail-with-body -sS http://localhost:8000/v1/render -F file=@photo.jpg \
  -F 'recipe={"version":1,"operations":[{"op":"resize","width":640,"height":640}],"output":{"format":"webp","quality":85}}' \
  -o photo.webp
```

### Without Docker

PixMeld is also a Python package for Python 3.12 to 3.14 on Linux and macOS. The `ai` extra adds the inference runtime for background removal:

```sh
pipx install "pixmeld[ai]"    # or: uv tool install "pixmeld[ai]"
pixmeld model fetch fast
pixmeld serve
```

`pixmeld serve` listens on port 8000 of localhost, and keeps its jobs, results and models in `.pixmeld` in the current directory; set `PIXMELD_DATA` to keep them elsewhere. The release tests install the package on Linux and on macOS with Apple silicon.

### From an AI agent (MCP)

`pixmeld mcp` lets agents such as Claude Code, Claude Desktop and Cursor run tasks and recipes on files on your machine, using a running PixMeld server. For Claude Code:

```sh
claude mcp add pixmeld -- uvx --from "pixmeld[mcp]" pixmeld mcp
```

[Using PixMeld from AI agents](docs/mcp.md) covers other clients, remote servers with API keys, and the tools.

A running server also serves interactive API docs at `/docs`. To run PixMeld as an HTTPS service that only answers callers with an API key, follow the [step-by-step setup on an Ubuntu server](deploy/README.md#shared-https-server). To build it from source, see [Run from a checkout](CONTRIBUTING.md#run-from-a-checkout).

## Features

| Job | What you get |
|---|---|
| Resize and crop | Thumbnails, images that fit inside a box, or an exact crop. |
| Remove a background | A transparent cutout of a person or product, made by a U²-Net model. |
| Portraits | A cutout placed on a solid color or on your own background image, with optional headroom and a soft shadow. |
| Logos | The background keyed out of an opaque logo, empty space trimmed and, if you like, a new color. |
| Photo touch-ups | Sharpening, noise reduction, local contrast, black and white, or an outline-drawing effect. |
| PDFs and GIFs | A picture of a PDF's first page, or an animated GIF that keeps its frame timing. |

PixMeld reads JPEG, PNG, GIF, WebP, BMP, TIFF and PDF, and writes PNG, JPEG, WebP or GIF. What it combines:

- **Portrait composition.** Place a cutout on a color or a photo with set headroom, position, shoulder crop and shadow, so a set of portraits lines up.
- **Logo preparation.** Key out a logo's background, trim the margins and recolor it in one request.
- **One request, one encoding.** A recipe chains operations and encodes the result once, so no quality is lost between steps.
- **Durable jobs with safe retries.** Submitted jobs are kept in a small on-disk database. Retrying with the same idempotency key returns the same job instead of starting a new one.
- **Separate workers.** Ordinary image work and AI cutouts run in separate worker processes, so a slow cutout does not hold up thumbnails.
- **AI on the CPU.** The U²-Net models run inside the same container, with no GPU or separate AI server.
- **A documented API.** The [HTTP API reference](docs/api.md) covers every endpoint, field and error, and [openapi.json](docs/openapi.json) has the schema for API clients and code generators.

## More examples

Each example shows an input and what PixMeld returned for the request under it. The inputs were made with an image-generation model, and the people are not real. [scripts/readme_examples.py](scripts/readme_examples.py) sends the same requests to regenerate the outputs. Transparent areas show as a checkerboard.

**Turn an office snapshot into a staff portrait.** The quality model cuts out the person, who is placed on a brand color, or on a background photo uploaded with the request, here softened with a slight blur. Both get headroom above the head and a soft shadow. Fetch the quality model once with `pixmeld model fetch quality`.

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
  -F 'options={"cutout":{"method":"ai","model":"quality"},"layout":{"width":800,"height":960,"background":"#dce4ef","headroom":0.08,"fill_below_headroom":true,"shadow":true}}' -o portrait.png

# On an uploaded background
curl --fail-with-body -sS http://localhost:8000/v1/images/portrait \
  -F file=@headshot.jpg -F background=@terrace.jpg \
  -F 'options={"cutout":{"method":"ai","model":"quality"},"layout":{"width":800,"height":960,"background_asset":"background","background_blur":6,"headroom":0.08,"fill_below_headroom":true,"shadow":true}}' -o portrait-terrace.png
```

**Lift a logo off a paper scan, then recolor it.** The logo task keys out the paper, trims the empty margins and adds 24 transparent pixels around the logo. A scan's paper has some texture, so a wider keying tolerance than the default removes it cleanly. Give the logo task a color and follow it with a canvas to get a one-color version on a solid background.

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

**Brighten a dull phone photo, or make it black and white.** A three-step recipe lifts the exposure, adds contrast and color, brings out local contrast and sharpens a little. For black and white, a recipe brings out local contrast first, drops the color, then stretches the tones so the darkest parts reach black and the sky reaches near white, adds a little contrast and sharpens.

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

**Fix or restyle a photo with one effect.** Autocontrast stretches each color channel to its full range, which takes the color cast and haze out of a faded print. Denoise is a median filter that removes isolated specks, as from dust on a scan or dead sensor pixels; specks were added to this photo for the example. The outline style smooths the photo, then traces its edges as a line drawing.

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

**Cut a product out of a kitchen photo.** Remove-background with its defaults: the fast model finds the mug, then the result is cropped to it.

| Before | After |
|:---:|:---:|
| <img src="docs/images/examples/product-before.jpg" alt="A green mug with a wooden handle on a cluttered kitchen counter" width="300"> | <img src="docs/images/examples/product-after.webp" alt="The mug alone on a transparent background" width="300"> |

```sh
curl --fail-with-body -sS http://localhost:8000/v1/images/remove-background \
  -F file=@mug.jpg -o mug.png
```

## Use cases

- **Event and conference sites.** Speaker cards and sponsor walls from whatever photos and logos people send.
- **Team pages.** Matching staff portraits from office snapshots.
- **Online shops.** Product cutouts and thumbnails from phone photos.
- **Apps that accept uploads.** Avatars, previews and size limits applied on your own server before the images are stored.
- **Publishing tools.** Thumbnails, PDF first-page previews and photo touch-ups inside a content pipeline.

## Benchmarks

Measured for 0.2.0rc1 on the laptop described above, from a source checkout with one thread per native library. Times are the median and 95th percentile of 20 warm requests per case (10 with the quality model), in milliseconds.

| Operation | Fast model | Quality model |
|---|---:|---:|
| Thumbnail | 113 / 125 | 109 / 133 |
| Logo recolor and trim | 38 / 64 | 43 / 68 |
| Portrait on a solid background | 120 / 146 | 119 / 126 |
| AI portrait | 663 / 714 | 1452 / 1604 |
| Thumbnail while AI portraits run | 119 / 128 | 126 / 131 |

All processes together peaked at 1115 MiB of memory with the fast model and 1711 MiB with the quality model. These numbers describe that laptop, not the supported Linux container. [The benchmark page](bench/README.md) has the method, the raw results and how to repeat it on your own host.

## Documentation

- [Using PixMeld](docs/usage.md): tasks and recipes, every recipe operation, jobs, API keys and rendering controls.
- [Image endpoints](docs/image-endpoints.md): each named task with an example.
- [Using PixMeld from AI agents](docs/mcp.md): the MCP server for Claude Code, Claude Desktop, Cursor and others.
- [HTTP API reference](docs/api.md) and [openapi.json](docs/openapi.json).
- [Deployment guide](deploy/README.md): local install, the HTTPS server with API keys, models, upgrades and build verification.
- [Operations and scaling](docs/operations.md), [release notes, verification and rollback](docs/release-notes.md).
- [Measured performance](bench/README.md) and the [portrait comparison](bench/quality-report.md).
- [Migrating from the original service](docs/parity.md), [generated client smoke test](scripts/sdk-smoke/client.ts).
- [Contributing](CONTRIBUTING.md), [security](SECURITY.md) and [third-party notices](THIRD_PARTY.md).

Copyright © 2026 Teemu Arina. PixMeld is licensed under [AGPL-3.0-only](LICENSE). Set `PIXMELD_SOURCE_URL` to a downloadable corresponding-source location for the exact revision you operate, accessible to your network users. The service exposes the location at `/source`.
