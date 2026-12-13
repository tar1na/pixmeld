# Using PixMeld

This page covers the two ways to ask for an image, the recipe operations, jobs, authentication and the rendering controls. The [HTTP API reference](api.md) lists every endpoint, field and error, and the [image endpoints](image-endpoints.md) page describes each named task with an example.

## Tasks and recipes

There are two ways to ask for an image:

- **One task.** Post the image to a [named endpoint](image-endpoints.md), such as `/v1/images/thumbnail` or `/v1/images/remove-background`, and the finished image comes back in the response.
- **A recipe.** For several steps, send a short JSON recipe with the image, for example "trim, resize, then save as WebP". PixMeld applies the steps in order and returns the result in the same way.

For slow work, or when a client needs to retry safely, submit the recipe as a job instead and collect the result when it is ready. Jobs are kept in a small database on disk, and finished results stay available for 24 hours by default.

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
| `portrait.v1` | Cut out, trim, optionally mirror with `flip_portrait`, and place with `layout`. Defaults to AI removal. See [the offline chroma example](../examples/portrait.json). |
| `logo.v1` | Preserve existing transparency or key the corner background color on opaque images, trim, add padding and optionally recolor. See [the logo example](../examples/logo.json). |
| `remove-background.v1` | AI cutout with the fast model, one-pixel gap closing, and a crop around the largest subject. Set trim to null to keep the source frame. |
| `enhance.v1` | Preset styles photo, detail, denoise, and outline. |

The [API reference](api.md#schemas) lists every field, enum, bound and default, and a running server serves the same JSON Schema at `/v1/recipe-schema`. JPEG, PNG, GIF, WebP, BMP, and TIFF inputs are supported. PDF inputs render page one at 2× scale. Non-GIF output uses frame one. GIF output carries frame delays and loop settings. PixMeld applies EXIF orientation, converts embedded color profiles to sRGB, strips input metadata, and flattens transparency onto white for JPEG. PNG output keeps an alpha channel even when every pixel is opaque, so a JPEG photo saved as PNG becomes RGBA. The exception is a recipe that only resizes a JPEG without an embedded color profile, which stays RGB. WebP and JPEG output of an opaque result has no alpha channel. To get JPEG for opaque results and PNG for transparent ones, set the output format to `auto`.

## HTTP API

For a single task, post an image directly to a [named image endpoint](image-endpoints.md), such as `/v1/images/remove-background`, `/v1/images/portrait`, or `/v1/images/trim`. Use a recipe for a sequence or a durable job. The [HTTP API reference](api.md) covers every request and response in detail, and [openapi.json](openapi.json) has the same schema for API clients and code generators.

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

The Compose port binds to localhost. Local mode uses one shared caller identity. Set `PIXMELD_API_KEYS` to comma-separated high-entropy secrets before sharing the service and terminate TLS at your reverse proxy. Send `Authorization: Bearer <key>` on every processing, job, and metrics request. Each key owns its jobs. Rotate keys after draining or retrieving their outstanding jobs. On a shared server, mount the keys as a file with `PIXMELD_API_KEYS_FILE` and set `PIXMELD_REQUIRE_AUTH=1` so that startup fails without them. The [HTTPS deployment kit](../deploy/README.md) does both.

## Rendering controls in 0.2

- **Resize and rotate.** Give resize a width, a height, or both. One dimension preserves aspect ratio. Set shrink_only for maximum bounds or thumbnails. Set rotate.expand to false to retain the original frame.
- **Cutouts.** AI accepts model fast (U²-Net small, the default), portrait (ormbg, the default for portrait.v1, people only), portrait-fast (MODNet, people only, about a quarter of portrait's time) or quality (full U²-Net). `pixmeld model fetch` downloads fast and portrait; fetch the others by name. After the model's mask, AI cutouts re-estimate alpha in a narrow band around the edge from the photo with closed-form matting; set refine_edges to false to skip it. Set precise to true to let SAM 2.1 tiny redraw the object inside the model's box before that, which drops clutter around products at a few seconds more per image; it needs `pixmeld model fetch precise` and can bite into thin parts. The [quality portrait recipe](../examples/quality-portrait.json) demonstrates the full model. Adaptive preserves existing transparency, uses chroma on a uniform border, and uses AI on a complex border. On a chroma cutout's outer edge, where it meets the background, alpha comes from how far each anti-aliased pixel sits between the background color and the nearest strong foreground color, and those pixels take that foreground color. This removes the light or dark fringe a logo keeps from its old background. Contrast and edge preprocessing affect the inferred mask only. Shrink erodes the mask in pixels; feather softens it; black/white specify normalized levels; supersample accepts 1, 2 or 3. Existing auto recipes keep their original behavior.
- **Composition.** Canvas dimensions accept pixels, source (original oriented source dimension), or aspect (derive from the other dimension and the original source ratio). Position the subject with margin, headroom, fill_below_headroom and shoulder_crop. For a background asset, choose cover, contain, or stretch and set background_opacity, background_blur, and background_tint. A structured shadow accepts color, opacity, dx, dy, blur, and spread. Portrait clean_lower_edge trims detached lower specks. Logo trim=false preserves the full canvas and padding adds a transparent border independently.
- **Color and encoding.** Adjust.lighten adds a fraction of full brightness to each RGB channel. The [photo](../examples/photo.v1.json), [detail](../examples/detail.v1.json), and [denoise](../examples/denoise.v1.json) recipes illustrate enhancement. Explicit output.format=auto resolves based on final transparency. WebP accepts lossless=true. Existing recipes default to PNG.
