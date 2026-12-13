# HTTP API reference

This reference is generated from the OpenAPI schema of PixMeld 0.3.1 by `scripts/api_docs.py`. The same schema is in [openapi.json](openapi.json): import it into an API client such as Postman or Insomnia, or generate a typed client from it. A running server also serves it at `/openapi.json`, with interactive docs at `/docs`.

Examples in this reference use `http://localhost:8000`, the address of the local Compose install.

## Authentication

Without configured keys, every caller shares one identity. When `PIXMELD_API_KEYS` or `PIXMELD_API_KEYS_FILE` sets keys, send `Authorization: Bearer <key>` on every processing, job and metrics request. Each key owns its jobs: another key gets 404 for them. `/health`, `/ready`, `/source`, `/v1/recipe-schema`, `/docs` and `/openapi.json` never need a key.

## Sending an image

Endpoints that process an image accept two request formats:

- **Upload** (`multipart/form-data`): the image in the `file` field, plus JSON text fields. `/v1/render` and `/v1/jobs` take a `recipe`; the [image task endpoints](#image-tasks) take `options` and `output`. An optional `background` file is an image a canvas can place behind the subject with `"background_asset":"background"`.
- **Remote source** (`application/json`): only when the server sets `PIXMELD_REMOTE=1`. The body names a public HTTPS `source` URL, and optionally a `background` URL, instead of uploading files. See [RemoteRequest](#remoterequest).

```sh
curl --fail-with-body -sS http://localhost:8000/v1/render \
  -F file=@photo.jpg -F 'recipe={"version":1,"operations":[{"op":"resize","width":640}],"output":{"format":"webp"}}' \
  -o photo.webp
```

A successful render returns the encoded image with the matching `Content-Type` (`image/png`, `image/jpeg`, `image/webp` or `image/gif`).

## Errors

Errors return JSON in the [ErrorResponse](#errorresponse) shape. `detail` is a message, or for an invalid request a list of [FieldError](#fielderror) objects that point at the offending field:

```json
{"detail":[{"loc":["operations",0,"resize","width"],"msg":"Input should be less than or equal to 8192"}]}
```

| Status | Meaning |
|---|---|
| 400 | Malformed multipart data |
| 401 | Bearer key required |
| 404 | Unknown or expired job |
| 408 | Client disconnected |
| 409 | Conflicting request or pending result |
| 413 | Asset exceeds byte limit |
| 415 | Unsupported content type |
| 422 | Invalid recipe or image |
| 429 | Queue or storage is full |
| 500 | Processing failed |
| 503 | Model unavailable or deadline exceeded |

When a 409, 429 or 503 response carries `Retry-After`, wait that many seconds before retrying.

## Service endpoints

### `GET /health`

Liveness: `{"status":"alive"}` while the process runs.

No key needed.

| Status | Meaning | Body | Headers |
|---|---|---|---|
| 200 | Successful Response | JSON |  |

### `GET /ready`

Readiness: 200 when the job store and every worker are healthy, otherwise 503. Reports which background-removal models are installed and verified.

No key needed.

| Status | Meaning | Body | Headers |
|---|---|---|---|
| 200 | Successful Response | JSON |  |

### `GET /metrics`

Job counts by state, render totals and worker memory.

Needs a key when keys are configured.

| Status | Meaning | Body | Headers |
|---|---|---|---|
| 200 | Successful Response | JSON |  |

### `GET /v1/recipe-schema`

The JSON Schema of [Recipe](#recipe), with every operation, enum, limit and default.

No key needed.

| Status | Meaning | Body | Headers |
|---|---|---|---|
| 200 | Successful Response | JSON |  |

### `GET /source`

Where to download the corresponding source of the running build, as the AGPL requires.

No key needed.

| Status | Meaning | Body | Headers |
|---|---|---|---|
| 200 | Successful Response | JSON |  |

## Rendering and jobs

### `POST /v1/jobs`

Queue a [Recipe](#recipe) and return 202 with a [JobStatus](#jobstatus) and a `Location` header. Send `Idempotency-Key` to make retries safe: the same key with the same content returns the original job, and with different content returns 409.

Needs a key when keys are configured.

- `idempotency-key` (header)
- `multipart/form-data`: `file` (file, required), `background` (file), `recipe` ([Recipe](#recipe) as JSON text, required)
- `application/json` (remote source): [RemoteRequest](#remoterequest)

| Status | Meaning | Body | Headers |
|---|---|---|---|
| 202 | Successful Response | [JobStatus](#jobstatus) | `Location` |
| 400 | Malformed multipart data | [ErrorResponse](#errorresponse) |  |
| 401 | Bearer key required | [ErrorResponse](#errorresponse) |  |
| 409 | Conflicting request or pending result | [ErrorResponse](#errorresponse) | `Retry-After` |
| 413 | Asset exceeds byte limit | [ErrorResponse](#errorresponse) |  |
| 415 | Unsupported content type | [ErrorResponse](#errorresponse) |  |
| 422 | Invalid recipe or image | [ErrorResponse](#errorresponse) |  |
| 429 | Queue or storage is full | [ErrorResponse](#errorresponse) | `Retry-After` |

### `GET /v1/jobs/{key}`

The job's [JobStatus](#jobstatus): `queued`, `running`, `succeeded` or `failed`.

Needs a key when keys are configured.

- `key` (path parameter, required)

| Status | Meaning | Body | Headers |
|---|---|---|---|
| 200 | Successful Response | [JobStatus](#jobstatus) |  |
| 401 | Bearer key required | [ErrorResponse](#errorresponse) |  |
| 404 | Unknown or expired job | [ErrorResponse](#errorresponse) |  |
| 422 | Validation Error | [HTTPValidationError](#httpvalidationerror) |  |

### `GET /v1/jobs/{key}/result`

The finished image. Returns 409 with `Retry-After` while the job is pending, the job's own error status (422, 500 or 503) if it failed, and 404 once the result expires (24 hours by default).

Needs a key when keys are configured.

- `key` (path parameter, required)

| Status | Meaning | Body | Headers |
|---|---|---|---|
| 200 | Encoded image | image |  |
| 401 | Bearer key required | [ErrorResponse](#errorresponse) |  |
| 404 | Unknown or expired job | [ErrorResponse](#errorresponse) |  |
| 409 | Conflicting request or pending result | [ErrorResponse](#errorresponse) | `Retry-After` |
| 422 | Invalid recipe or image | [ErrorResponse](#errorresponse) |  |
| 500 | Processing failed | [ErrorResponse](#errorresponse) |  |
| 503 | Model unavailable or deadline exceeded | [ErrorResponse](#errorresponse) | `Retry-After` |

### `POST /v1/render`

Run a [Recipe](#recipe) and return the image in the response.

Needs a key when keys are configured.

- `multipart/form-data`: `file` (file, required), `background` (file), `recipe` ([Recipe](#recipe) as JSON text, required)
- `application/json` (remote source): [RemoteRequest](#remoterequest)

| Status | Meaning | Body | Headers |
|---|---|---|---|
| 200 | Encoded image | image |  |
| 400 | Malformed multipart data | [ErrorResponse](#errorresponse) |  |
| 401 | Bearer key required | [ErrorResponse](#errorresponse) |  |
| 408 | Client disconnected | [ErrorResponse](#errorresponse) |  |
| 413 | Asset exceeds byte limit | [ErrorResponse](#errorresponse) |  |
| 415 | Unsupported content type | [ErrorResponse](#errorresponse) |  |
| 422 | Invalid recipe or image | [ErrorResponse](#errorresponse) |  |
| 429 | Queue or storage is full | [ErrorResponse](#errorresponse) | `Retry-After` |
| 500 | Processing failed | [ErrorResponse](#errorresponse) |  |
| 503 | Model unavailable or deadline exceeded | [ErrorResponse](#errorresponse) | `Retry-After` |

## Image tasks

`POST /v1/images/{task}` runs one operation without writing a recipe. Upload the image as `file` with optional JSON text fields `options` (the task's options) and `output` (an [Output](#output)), or send the remote-source JSON. Responses are the same as for [`POST /v1/render`](#post-v1render). The [image endpoints guide](image-endpoints.md) has an options example for every task.

| Endpoint | Options | Remote-source body |
|---|---|---|
| `POST /v1/images/resize` | [Resize](#resize) | [RemoteResize](#remoteresize) |
| `POST /v1/images/thumbnail` | [Thumbnail](#thumbnail) | [RemoteThumbnail](#remotethumbnail) |
| `POST /v1/images/crop` | [Crop](#crop) | [RemoteCrop](#remotecrop) |
| `POST /v1/images/flip` | [Flip](#flip) | [RemoteFlip](#remoteflip) |
| `POST /v1/images/rotate` | [Rotate](#rotate) | [RemoteRotate](#remoterotate) |
| `POST /v1/images/adjust` | [Adjust](#adjust) | [RemoteAdjust](#remoteadjust) |
| `POST /v1/images/effect` | [Effect](#effect) | [RemoteEffect](#remoteeffect) |
| `POST /v1/images/enhance` | [Enhance](#enhance) | [RemoteEnhance](#remoteenhance) |
| `POST /v1/images/remove-background` | [BackgroundRemoval](#backgroundremoval) | [RemoteBackgroundRemoval](#remotebackgroundremoval) |
| `POST /v1/images/trim` | [Trim](#trim) | [RemoteTrim](#remotetrim) |
| `POST /v1/images/close-mask` | [CloseMask](#closemask) | [RemoteCloseMask](#remoteclosemask) |
| `POST /v1/images/canvas` | [Canvas](#canvas) | [RemoteCanvas](#remotecanvas) |
| `POST /v1/images/logo` | [Logo](#logo) | [RemoteLogo](#remotelogo) |
| `POST /v1/images/portrait` | [Portrait](#portrait) | [RemotePortrait](#remoteportrait) |

## Schemas

Fields marked required must be sent; every other field may be left out to use its default.

### ErrorResponse

| Field | Type | Default | Limits |
|---|---|---|---|
| `detail` | string or array of [FieldError](#fielderror) | required |  |

### FieldError

| Field | Type | Default | Limits |
|---|---|---|---|
| `loc` | array of string or integer | required |  |
| `msg` | string | required |  |

### HTTPValidationError

| Field | Type | Default | Limits |
|---|---|---|---|
| `detail` | array of [ValidationError](#validationerror) | optional |  |

### JobStatus

| Field | Type | Default | Limits |
|---|---|---|---|
| `id` | string | required |  |
| `state` | `"queued"` \| `"running"` \| `"succeeded"` \| `"failed"` | required |  |
| `status_url` | string | required |  |
| `result_url` | string or null | required |  |
| `error` | string or null | required |  |

### ValidationError

| Field | Type | Default | Limits |
|---|---|---|---|
| `loc` | array of string or integer | required |  |
| `msg` | string | required |  |
| `type` | string | required |  |
| `input` | any | optional |  |
| `ctx` | object | optional |  |

### Adjust

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"adjust"` | `"adjust"` |  |
| `lighten` | number | `0` | ≥ -1, ≤ 1 |
| `brightness` | number | `1` | ≥ 0, ≤ 4 |
| `contrast` | number | `1` | ≥ 0, ≤ 4 |
| `saturation` | number | `1` | ≥ 0, ≤ 4 |
| `opacity` | number | `1` | ≥ 0, ≤ 1 |

### BackgroundCutout

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"cutout"` | `"cutout"` |  |
| `method` | `"auto"` \| `"chroma"` \| `"ai"` \| `"alpha"` \| `"adaptive"` | `"ai"` |  |
| `color` | string or null | `null` | matches `^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$` |
| `model` | `"fast"` \| `"portrait"` \| `"portrait-fast"` \| `"quality"` | `"fast"` |  |
| `enhance_contrast` | boolean | `false` |  |
| `enhance_edges` | boolean | `false` |  |
| `refine_edges` | boolean | `true` |  |
| `precise` | boolean | `false` |  |
| `close_radius` | integer | `1` | ≥ 0, ≤ 5 |
| `shrink` | integer | `0` | ≥ 0, ≤ 5 |
| `black` | number | `0` | ≥ 0, ≤ 1 |
| `white` | number | `1` | ≥ 0, ≤ 1 |
| `supersample` | `1` \| `2` \| `3` | `1` |  |
| `tolerance` | integer | `28` | ≥ 1, ≤ 220 |
| `feather` | number | `0` | ≥ 0, ≤ 5 |

### BackgroundRemoval

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"remove-background.v1"` | `"remove-background.v1"` |  |
| `cutout` | [BackgroundCutout](#backgroundcutout) | optional |  |
| `trim` | [Trim](#trim) or null | optional |  |

### Canvas

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"canvas"` | `"canvas"` |  |
| `width` | integer or `"source"` \| `"aspect"` | `1080` | ≥ 1, ≤ 8192 |
| `height` | integer or `"source"` \| `"aspect"` | `1080` | ≥ 1, ≤ 8192 |
| `background` | string | `"#ffffffff"` | matches `^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$` |
| `background_asset` | `"background"` or null | `null` |  |
| `position` | `"left"` \| `"center"` \| `"right"` \| `"bottom-left"` \| `"bottom-right"` \| `"left-out"` \| `"right-out"` | `"center"` |  |
| `scale` | number | `0.85` | > 0, ≤ 1 |
| `headroom` | number or null | `null` | ≥ 0, ≤ 1 |
| `margin` | integer | `0` | ≥ 0, ≤ 1024 |
| `fill_below_headroom` | boolean | `false` |  |
| `shoulder_crop` | number or null | `null` | ≥ 0, ≤ 1 |
| `background_fit` | `"cover"` \| `"contain"` \| `"stretch"` | `"cover"` |  |
| `background_opacity` | number | `1` | ≥ 0, ≤ 1 |
| `background_blur` | number | `0` | ≥ 0, ≤ 100 |
| `background_tint` | string or null | `null` | matches `^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$` |
| `shadow` | boolean or [Shadow](#shadow) | `false` |  |

### CloseMask

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"close_mask"` | `"close_mask"` |  |
| `radius` | integer | `1` | ≥ 1, ≤ 5 |

### Crop

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"crop"` | `"crop"` |  |
| `x` | integer | required | ≥ 0 |
| `y` | integer | required | ≥ 0 |
| `width` | integer | required | ≥ 1, ≤ 8192 |
| `height` | integer | required | ≥ 1, ≤ 8192 |

### Cutout

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"cutout"` | `"cutout"` |  |
| `method` | `"auto"` \| `"chroma"` \| `"ai"` \| `"alpha"` \| `"adaptive"` | `"auto"` |  |
| `color` | string or null | `null` | matches `^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$` |
| `model` | `"fast"` \| `"portrait"` \| `"portrait-fast"` \| `"quality"` | `"fast"` |  |
| `enhance_contrast` | boolean | `false` |  |
| `enhance_edges` | boolean | `false` |  |
| `refine_edges` | boolean | `true` |  |
| `precise` | boolean | `false` |  |
| `close_radius` | integer | `0` | ≥ 0, ≤ 5 |
| `shrink` | integer | `0` | ≥ 0, ≤ 5 |
| `black` | number | `0` | ≥ 0, ≤ 1 |
| `white` | number | `1` | ≥ 0, ≤ 1 |
| `supersample` | `1` \| `2` \| `3` | `1` |  |
| `tolerance` | integer | `28` | ≥ 1, ≤ 220 |
| `feather` | number | `0` | ≥ 0, ≤ 5 |

### Effect

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"effect"` | `"effect"` |  |
| `kind` | `"invert"` \| `"grayscale"` \| `"blur"` \| `"sharpen"` \| `"autocontrast"` \| `"denoise"` \| `"edge_outline"` \| `"local_contrast"` \| `"edge_preserving_denoise"` | required |  |
| `radius` | number | `2` | ≥ 0.1, ≤ 25 |

### Enhance

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"enhance.v1"` | `"enhance.v1"` |  |
| `style` | `"photo"` \| `"detail"` \| `"denoise"` \| `"outline"` | `"photo"` |  |

### Flip

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"flip"` | `"flip"` |  |
| `axis` | `"horizontal"` \| `"vertical"` | `"horizontal"` |  |

### Logo

| Field | Type | Default | Limits |
|---|---|---|---|
| `trim_region` | `"all"` \| `"largest"` | `"all"` |  |
| `trim` | boolean | `true` |  |
| `op` | `"logo.v1"` | `"logo.v1"` |  |
| `cutout` | [Cutout](#cutout) | optional |  |
| `padding` | integer | `4` | ≥ 0, ≤ 256 |
| `color` | string or null | `null` | matches `^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$` |

### Output

| Field | Type | Default | Limits |
|---|---|---|---|
| `format` | `"png"` \| `"jpeg"` \| `"webp"` \| `"gif"` \| `"auto"` | `"png"` |  |
| `lossless` | boolean | `false` |  |
| `quality` | integer | `85` | ≥ 1, ≤ 100 |

### Pad

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"pad"` | `"pad"` |  |
| `pixels` | integer | `0` | ≥ 0, ≤ 256 |

### Portrait

| Field | Type | Default | Limits |
|---|---|---|---|
| `trim_region` | `"all"` \| `"largest"` | `"all"` |  |
| `op` | `"portrait.v1"` | `"portrait.v1"` |  |
| `cutout` | [Cutout](#cutout) | optional |  |
| `layout` | [Canvas](#canvas) | optional |  |
| `clean_lower_edge` | boolean | `false` |  |
| `flip_portrait` | boolean | `false` |  |

### Recipe

| Field | Type | Default | Limits |
|---|---|---|---|
| `version` | `1` | `1` |  |
| `operations` | array of [Resize](#resize) or [Crop](#crop) or [Flip](#flip) or [Rotate](#rotate) or [Adjust](#adjust) or [Effect](#effect) or [Cutout](#cutout) or [BackgroundRemoval](#backgroundremoval) or [Enhance](#enhance) or [CloseMask](#closemask) or [Pad](#pad) or [Trim](#trim) or [Tint](#tint) or [Canvas](#canvas) or [Portrait](#portrait) or [Logo](#logo) | optional | 0–24 items |
| `output` | [Output](#output) | optional |  |

### Resize

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"resize"` | `"resize"` |  |
| `width` | integer or null | `null` | ≥ 1, ≤ 8192 |
| `height` | integer or null | `null` | ≥ 1, ≤ 8192 |
| `shrink_only` | boolean | `false` |  |
| `fit` | `"contain"` \| `"cover"` \| `"stretch"` | `"contain"` |  |

### Rotate

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"rotate"` | `"rotate"` |  |
| `expand` | boolean | `true` |  |
| `degrees` | number | required | ≥ -360, ≤ 360 |

### Shadow

| Field | Type | Default | Limits |
|---|---|---|---|
| `color` | string | `"#000000"` | matches `^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$` |
| `opacity` | number | `0.43` | ≥ 0, ≤ 1 |
| `dx` | integer | `8` | ≥ -1024, ≤ 1024 |
| `dy` | integer | `12` | ≥ -1024, ≤ 1024 |
| `blur` | number | `10` | ≥ 0, ≤ 100 |
| `spread` | integer | `0` | ≥ 0, ≤ 32 |

### Tint

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"tint"` | `"tint"` |  |
| `color` | string | required | matches `^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$` |

### Trim

| Field | Type | Default | Limits |
|---|---|---|---|
| `region` | `"all"` \| `"largest"` | `"all"` |  |
| `margin` | integer | `0` | ≥ 0, ≤ 256 |
| `clean_lower_edge` | boolean | `false` |  |
| `op` | `"trim"` | `"trim"` |  |
| `padding` | integer | `0` | ≥ 0, ≤ 256 |

### RemoteRequest

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `recipe` | [Recipe](#recipe) | required |  |

### RemoteResize

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [Resize](#resize) | required |  |
| `output` | [Output](#output) | optional |  |

### Thumbnail

| Field | Type | Default | Limits |
|---|---|---|---|
| `op` | `"resize"` | `"resize"` |  |
| `width` | integer | `150` | ≥ 1, ≤ 8192 |
| `height` | integer | `150` | ≥ 1, ≤ 8192 |
| `shrink_only` | `true` | `true` |  |
| `fit` | `"contain"` | `"contain"` |  |

### RemoteThumbnail

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [Thumbnail](#thumbnail) | optional |  |
| `output` | [Output](#output) | optional |  |

### RemoteCrop

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [Crop](#crop) | required |  |
| `output` | [Output](#output) | optional |  |

### RemoteFlip

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [Flip](#flip) | optional |  |
| `output` | [Output](#output) | optional |  |

### RemoteRotate

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [Rotate](#rotate) | required |  |
| `output` | [Output](#output) | optional |  |

### RemoteAdjust

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [Adjust](#adjust) | optional |  |
| `output` | [Output](#output) | optional |  |

### RemoteEffect

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [Effect](#effect) | required |  |
| `output` | [Output](#output) | optional |  |

### RemoteEnhance

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [Enhance](#enhance) | optional |  |
| `output` | [Output](#output) | optional |  |

### RemoteBackgroundRemoval

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [BackgroundRemoval](#backgroundremoval) | optional |  |
| `output` | [Output](#output) | optional |  |

### RemoteTrim

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [Trim](#trim) | optional |  |
| `output` | [Output](#output) | optional |  |

### RemoteCloseMask

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [CloseMask](#closemask) | optional |  |
| `output` | [Output](#output) | optional |  |

### RemoteCanvas

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [Canvas](#canvas) | optional |  |
| `output` | [Output](#output) | optional |  |

### RemoteLogo

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [Logo](#logo) | optional |  |
| `output` | [Output](#output) | optional |  |

### RemotePortrait

| Field | Type | Default | Limits |
|---|---|---|---|
| `source` | string | required | at most 8192 characters |
| `background` | string or null | `null` | at most 8192 characters |
| `options` | [Portrait](#portrait) | optional |  |
| `output` | [Output](#output) | optional |  |
