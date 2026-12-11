<h1 align="center"><img src="docs/images/pixmeld-lockup.svg" alt="PixMeld" width="480"></h1>

PixMeld is an image service you run on your own server. You send it a picture and say what you want done, and it sends back the finished image: a thumbnail, a portrait with the background removed, a tidied-up logo, a sharper photo, or a preview of a PDF's first page.

It is meant for websites and apps that do the same image work again and again, such as product photos, staff portraits or user uploads, and that want to keep those images on their own hardware instead of sending them to an outside service. PixMeld runs as one Docker container on an ordinary server. It needs no GPU, and once you have downloaded the model, background removal runs entirely on your server.

## What it can do

| Job | What you get |
|---|---|
| Resize and crop | Thumbnails, images that fit inside a box, or an exact crop. |
| Remove a background | A transparent cutout of a person or product, made by a U²-Net model. |
| Portraits | A cutout placed on a solid color or on your own background image, with optional headroom and a soft shadow. |
| Logos | The background keyed out of an opaque logo, empty space trimmed and, if you like, a new color. |
| Photo touch-ups | Sharpening, noise reduction, local contrast, or an outline-drawing effect. |
| PDFs and GIFs | A picture of a PDF's first page, or an animated GIF that keeps its frame timing. |

PixMeld reads JPEG, PNG, GIF, WebP, BMP, TIFF and PDF, and writes PNG, JPEG, WebP or GIF.

## Examples

Each pair shows an input and what PixMeld returned for the request under it. The inputs were made with an image-generation model, and the person is not real. [scripts/readme_examples.py](scripts/readme_examples.py) sends the same requests to regenerate the outputs. Transparent areas show as a checkerboard.

**Cut a product out of a kitchen photo.** Remove-background with its defaults: the fast model finds the mug, then the result is cropped to it.

| Before | After |
|:---:|:---:|
| <img src="docs/images/examples/product-before.jpg" alt="A green mug with a wooden handle on a cluttered kitchen counter" width="300"> | <img src="docs/images/examples/product-after.webp" alt="The mug alone on a transparent background" width="300"> |

```sh
curl --fail-with-body -sS http://localhost:8000/v1/images/remove-background \
  -F file=@mug.jpg -o mug.png
```

**Turn an office snapshot into a staff portrait.** The quality model cuts out the person, who is placed on a brand color, or on a background photo uploaded with the request, here softened with a slight blur. Both get headroom above the head and a soft shadow. Fetch the quality model once with `pixmeld model fetch quality`.

| Before | Uploaded background | On a brand color | On the new background |
|:---:|:---:|:---:|:---:|
| <img src="docs/images/examples/portrait-before.jpg" alt="A smiling woman in a navy blazer in a busy open-plan office" width="200"> | <img src="docs/images/examples/portrait-background.jpg" alt="A sunny rooftop terrace with olive trees and a city skyline" width="200"> | <img src="docs/images/examples/portrait-after.webp" alt="The same woman on a plain light blue background with a soft shadow" width="200"> | <img src="docs/images/examples/portrait-new-background.webp" alt="The same woman standing in front of the blurred rooftop terrace" width="200"> |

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

| Before | Transparent | Black on white | White on black |
|:---:|:---:|:---:|:---:|
| <img src="docs/images/examples/logo-before.jpg" alt="A teal bakery logo printed on off-white paper with wide margins" width="200"> | <img src="docs/images/examples/logo-after.webp" alt="The teal logo alone on a transparent background" width="200"> | <img src="docs/images/examples/logo-black-on-white.webp" alt="The logo in black, centered on a white square" width="200"> | <img src="docs/images/examples/logo-white-on-black.webp" alt="The logo in white, centered on a black square" width="200"> |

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

| Before | Color | Black and white |
|:---:|:---:|:---:|
| <img src="docs/images/examples/photo-before.jpg" alt="A hazy, dim photo of a harbour town at dusk" width="260"> | <img src="docs/images/examples/photo-after.webp" alt="The same harbour, brighter and more colorful" width="260"> | <img src="docs/images/examples/photo-grayscale.webp" alt="The same harbour in black and white, from deep black shadows to a bright sky" width="260"> |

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

| Effect | Before | After |
|:---:|:---:|:---:|
| Autocontrast | <img src="docs/images/examples/autocontrast-before.jpg" alt="A faded, yellowed photo of a lighthouse on a rocky coast" width="300"> | <img src="docs/images/examples/autocontrast-after.webp" alt="The same lighthouse with a blue sea and dark rocks restored" width="300"> |
| Denoise | <img src="docs/images/examples/denoise-before.jpg" alt="A tabby cat on a windowsill, covered in black and white specks" width="300"> | <img src="docs/images/examples/denoise-after.webp" alt="The same cat with the specks removed" width="300"> |
| Outline | <img src="docs/images/examples/outline-before.jpg" alt="A red bicycle with a wicker basket against a white wall" width="300"> | <img src="docs/images/examples/outline-after.webp" alt="The bicycle as glowing outlines on black" width="300"> |

```sh
curl --fail-with-body -sS http://localhost:8000/v1/images/effect \
  -F file=@lighthouse.jpg -F 'options={"kind":"autocontrast"}' -o lighthouse.png

curl --fail-with-body -sS http://localhost:8000/v1/images/effect \
  -F file=@cat.jpg -F 'options={"kind":"denoise"}' -o cat.png

curl --fail-with-body -sS http://localhost:8000/v1/images/enhance \
  -F file=@bicycle.jpg -F 'options={"style":"outline"}' -o bicycle-outline.png
```

## How it works

There are two ways to ask for an image:

- **One task.** Post the image to a [named endpoint](docs/image-endpoints.md), such as `/v1/images/thumbnail` or `/v1/images/remove-background`, and the finished image comes back in the response.
- **A recipe.** For several steps, send a short JSON recipe with the image, for example "trim, resize, then save as WebP". PixMeld applies the steps in order and returns the result in the same way.

For slow work, or when a client needs to retry safely, submit the recipe as a job instead and collect the result when it is ready. Jobs are kept in a small database on disk, and finished results stay available for 24 hours by default.

## Try it

From a checkout, run:

```sh
docker compose up --build -d --wait
docker compose exec -T pixmeld python bench/fixtures.py /tmp/samples
docker compose cp pixmeld:/tmp/samples ./samples
curl --fail-with-body -sS http://localhost:8000/v1/render \
  -F file=@samples/photo.jpg -F 'recipe=<examples/thumbnail.json' -o thumbnail.jpg
```

The [HTTP API reference](docs/api.md) documents every endpoint, field and error, and a running server also serves interactive docs at `/docs`. The example recipes work offline. To use AI cutouts, run `docker compose exec pixmeld pixmeld model fetch` once. The command verifies the model checksum and stores it on the volume. A normal render never downloads a model. Then remove the background from the sample portrait:

```sh
curl --fail-with-body -sS http://localhost:8000/v1/images/remove-background \
  -F file=@samples/portrait.png -o cutout.png
```

To run the prebuilt image on a server without a checkout, follow [Run it on an Ubuntu server](#run-it-on-an-ubuntu-server) below or the [standalone deployment guide](deploy/README.md). Each [release](https://github.com/tar1na/pixmeld/releases) includes digest-pinned Compose files for a local install and for a shared HTTPS server.

For local development with Python 3.11 or 3.12:

```sh
uv sync --locked --python 3.11 --extra ai
uv run --no-sync pixmeld serve
```

## Run it on an Ubuntu server

These steps set up PixMeld as an HTTPS service that only processes requests carrying an API key. They use the release's `compose.https.yaml`: Caddy obtains a certificate for your hostname and passes requests on to PixMeld, which checks the key.

You need:

- An x86-64 server running Ubuntu 22.04, 24.04 or 26.04. The image is built for amd64 only, so `dpkg --print-architecture` must print `amd64`.
- A DNS name, such as images.example.org, pointing at the server, with inbound TCP ports 80 and 443 open in your provider's firewall.
- At least 4 GB of memory. The PixMeld container may use up to 3 GiB.

**1. Install Docker.** The Compose files need the Compose plugin 2.23.1 or later, so install Docker Engine from [Docker's apt repository](https://docs.docker.com/engine/install/ubuntu/):

```sh
sudo apt update
sudo apt install ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt update
sudo apt install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo docker compose version
```

On Ubuntu, Docker starts at boot by default.

**2. Download the Compose file and create a key.** Work in a directory of your own on the server:

```sh
mkdir ~/pixmeld && cd ~/pixmeld
curl -fsSLO https://github.com/tar1na/pixmeld/releases/latest/download/compose.https.yaml
install -d -m 700 secrets
(umask 077; openssl rand -hex 32 > secrets/api_keys)
chmod 444 secrets/api_keys
printf 'PIXMELD_DOMAIN=%s\n' images.example.org > .env
```

Replace images.example.org with your hostname. `secrets/api_keys` holds one key per line. The container runs as its own user, which needs the read bit on the file, and the private directory keeps other users on the server away from it.

**3. Start the service.**

```sh
sudo docker compose -f compose.https.yaml pull
sudo docker compose -f compose.https.yaml run --rm --no-deps pixmeld pixmeld preflight --require-auth
sudo docker compose -f compose.https.yaml up -d --wait
```

Preflight stops here if there is no key or the data volume is not writable. Both containers restart after a crash or a reboot (`restart: unless-stopped`), so PixMeld runs as a service without a systemd unit of its own. Only Caddy publishes ports (80 and 443). Docker opens published ports itself, bypassing ufw rules, and the PixMeld container publishes none.

**4. Check that the key is required.** With a photo on the server:

```sh
curl -fsS https://images.example.org/ready
curl -sS -o /dev/null -w '%{http_code}\n' -F file=@photo.jpg \
  https://images.example.org/v1/images/thumbnail
{ printf 'Authorization: Bearer '; head -n 1 secrets/api_keys; } | \
  curl --fail-with-body -sS -H @- -F file=@photo.jpg \
    https://images.example.org/v1/images/thumbnail -o thumbnail.png
```

The readiness check answers without a key. The upload without a key prints 401. The last request reads the key from standard input, which keeps it out of the command line, and writes a thumbnail. Give each client its key over a private channel. Clients send it in an `Authorization: Bearer` header.

For background removal and portraits, fetch a model onto the data volume once. The running service picks it up without a restart. The portrait example above uses the larger `quality` model, fetched the same way.

```sh
sudo docker compose -f compose.https.yaml run --rm --no-deps pixmeld pixmeld model fetch fast
```

The [deployment guide](deploy/README.md) covers more keys, key rotation, required models, memory limits and upgrades.

## Recipes

A recipe applies operations in order, then encodes once. This example trims empty space, resizes the subject to fit inside 640 × 640, and returns a WebP image.

```json
{"version":1,"operations":[{"op":"trim","padding":12},{"op":"resize","width":640,"height":640}],"output":{"format":"webp","quality":90}}
```

| Operation | Behavior |
|---|---|
| `resize`, `crop`, `rotate`, `flip` | Fit inside bounds, cover and center-crop, or stretch. Crop coordinates start at the top left of the current oriented image. Positive rotations are counterclockwise. |
| `adjust`, `effect` | Change brightness, contrast, saturation, or opacity. Effects include grayscale, invert, blur, sharpen, autocontrast, denoise (a median filter), edge_outline, local_contrast, and edge_preserving_denoise. |
| `cutout`, `trim`, `tint` | Preserve existing alpha, key a solid background, or run U2-Net inference. Trim to visible pixels and recolor without filling transparent holes. |
| `close_mask`, `pad` | Close small gaps in the alpha channel with a disk of radius 1–5 pixels, keeping soft edges. Add a transparent border of up to 256 pixels. |
| `canvas` | Place the subject on a solid color or an uploaded background. Set position, scale, headroom, and shadow. Headroom is the fraction of canvas height above the subject. |
| `portrait.v1` | Cut out, trim, optionally mirror with `flip_portrait`, and place with `layout`. Defaults to AI removal. See [the offline chroma example](examples/portrait.json). |
| `logo.v1` | Preserve existing transparency or key the corner background color on opaque images, trim, add padding and optionally recolor. See [the logo example](examples/logo.json). |
| `remove-background.v1` | AI cutout with the fast model, one-pixel gap closing, and a crop around the largest subject. Set trim to null to keep the source frame. |
| `enhance.v1` | Preset styles photo, detail, denoise, and outline. |

The [API reference](docs/api.md#schemas) lists every field, enum, bound and default, and a running server serves the same JSON Schema at `/v1/recipe-schema`. JPEG, PNG, GIF, WebP, BMP, and TIFF inputs are supported. PDF inputs render page one at 2× scale. Non-GIF output uses frame one. GIF output carries frame delays and loop settings. PixMeld applies EXIF orientation, converts embedded color profiles to sRGB, strips input metadata, and flattens transparency onto white for JPEG. PNG output keeps an alpha channel even when every pixel is opaque, so a JPEG photo saved as PNG becomes RGBA. The exception is a recipe that only resizes a JPEG without an embedded color profile, which stays RGB. WebP and JPEG output of an opaque result has no alpha channel. To get JPEG for opaque results and PNG for transparent ones, set the output format to `auto`.

## HTTP API

For a single task, post an image directly to a [named image endpoint](docs/image-endpoints.md), such as `/v1/images/remove-background`, `/v1/images/portrait`, or `/v1/images/trim`. Use a recipe for a sequence or a durable job. The [HTTP API reference](docs/api.md) covers every request and response in detail, and [openapi.json](docs/openapi.json) has the same schema for API clients and code generators.

| Request | Response |
|---|---|
| `POST /v1/render` | Encoded image with the matching MIME type and filename. Temporary job files are removed after the response bytes are ready. |
| `POST /v1/jobs` | HTTP 202 with an ID, status URL, and Location header. Use an optional `Idempotency-Key` for retries. Reusing the key with different content returns 409. |
| `GET /v1/jobs/{id}` | State is `queued`, `running`, `succeeded`, or `failed`. Completed jobs include a result URL or a processing error. |
| `GET /v1/jobs/{id}/result` | Encoded image, 409 while pending, the job's error status (422, 500, or 503) if it failed, or 404 after expiry. |

Both submission endpoints accept multipart fields `file`, `recipe` (JSON text), and an optional `background` file. Select that image with `"background_asset":"background"` in the canvas. With remote fetching enabled, send JSON containing `source`, optional `background`, and `recipe`. Sources must be public HTTPS assets on port 443. PixMeld validates each redirect and connects to the validated address with TLS hostname verification.

```sh
curl -sS --fail-with-body http://localhost:8000/v1/jobs \
  -H 'Idempotency-Key: product-logo-1' \
  -F file=@samples/logo.png -F 'recipe=<examples/logo.json'
# Poll the returned status_url and download result_url when state is succeeded.
```

The Compose port binds to localhost. Local mode uses one shared caller identity. Set `PIXMELD_API_KEYS` to comma-separated high-entropy secrets before sharing the service and terminate TLS at your reverse proxy. Send `Authorization: Bearer <key>` on every processing, job, and metrics request. Each key owns its jobs. Rotate keys after draining or retrieving their outstanding jobs. On a shared server, mount the keys as a file with `PIXMELD_API_KEYS_FILE` and set `PIXMELD_REQUIRE_AUTH=1` so that startup fails without them. The [HTTPS deployment kit](deploy/README.md) does both.

## Rendering controls in 0.2

- **Resize and rotate.** Give resize a width, a height, or both. One dimension preserves aspect ratio. Set shrink_only for maximum bounds or thumbnails. Set rotate.expand to false to retain the original frame.
- **Cutouts.** AI accepts model fast (default) or quality (full U²-Net). Fetch the profile once before use. The [quality portrait recipe](examples/quality-portrait.json) demonstrates the full model. Adaptive preserves existing transparency, uses chroma on a uniform border, and uses AI on a complex border. Contrast and edge preprocessing affect the inferred mask only. Shrink erodes the mask in pixels; feather softens it; black/white specify normalized levels; supersample accepts 1, 2 or 3. Existing auto recipes keep their original behavior.
- **Composition.** Canvas dimensions accept pixels, source (original oriented source dimension), or aspect (derive from the other dimension and the original source ratio). Position the subject with margin, headroom, fill_below_headroom and shoulder_crop. For a background asset, choose cover, contain, or stretch and set background_opacity, background_blur, and background_tint. A structured shadow accepts color, opacity, dx, dy, blur, and spread. Portrait clean_lower_edge trims detached lower specks. Logo trim=false preserves the full canvas and padding adds a transparent border independently.
- **Color and encoding.** Adjust.lighten adds a fraction of full brightness to each RGB channel. The [photo](examples/photo.v1.json), [detail](examples/detail.v1.json), and [denoise](examples/denoise.v1.json) recipes illustrate enhancement. Explicit output.format=auto resolves based on final transparency. WebP accepts lossless=true. Existing recipes default to PNG.

[HTTP API reference](docs/api.md) · [Operations and scaling](docs/operations.md) · [Release notes, verification, and rollback](docs/release-notes.md) · [Measured performance](bench/README.md) · [Portrait comparison](bench/quality-report.md) · [Migrating from the original service](docs/parity.md) · [Generated client smoke test](scripts/sdk-smoke/client.ts) · [Third-party notices](THIRD_PARTY.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

Copyright © 2026 Teemu Arina. PixMeld is licensed under [AGPL-3.0-only](LICENSE). Set `PIXMELD_SOURCE_URL` to a downloadable corresponding-source location for the exact revision you operate, accessible to your network users. The service exposes the location at `/source`.
