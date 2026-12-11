# Named image endpoints

Send a single task to `POST /v1/images/{task}`. The response contains the encoded image. Named endpoints share the recipe engine, bearer-key policy, byte limits, worker queues, and remote-fetch settings with `/v1/render`.

| Task | Options example | Equivalent recipe operation |
|---|---|---|
| resize | `{"width":960}` | resize |
| thumbnail | `{"width":160,"height":120}` | resize, contain, shrink_only; defaults to a 150 × 150 bounding box |
| crop | `{"x":8,"y":12,"width":200,"height":200}` | crop |
| rotate | `{"degrees":90,"expand":true}` | rotate |
| flip | `{"axis":"vertical"}` | flip |
| adjust | `{"brightness":1.1,"contrast":1.2}` | adjust |
| effect | `{"kind":"grayscale"}` | effect |
| enhance | `{"style":"detail"}` | enhance.v1; photo, detail, denoise or outline |
| remove-background | `{"cutout":{"model":"quality"},"trim":{"region":"largest","margin":8}}` | remove-background.v1 |
| close-mask | `{"radius":1}` | close_mask |
| trim | `{"region":"largest","padding":4}` | trim |
| canvas | `{"width":640,"height":480,"background":"#183248"}` | canvas |
| logo | `{"trim_region":"all","padding":12,"color":"#000000"}` | logo.v1 |
| portrait | `{"layout":{"width":800,"height":600,"shadow":true}}` | portrait.v1 |

**Upload.** Use multipart fields `file`, optional `background`, and JSON text fields `options` and `output`. Resize, crop, rotate and effect require options; other tasks have defaults. Output defaults to PNG, which keeps an alpha channel: every task except resize and thumbnail turns an opaque JPEG into an RGBA PNG. Send `output={"format":"jpeg"}`, or `{"format":"auto"}` to keep PNG for transparent results. To crop a cutout around its main subject and add eight transparent pixels:

```sh
curl --fail-with-body -sS http://localhost:8000/v1/images/trim \
  -F file=@cutout.png -F 'options={"region":"largest","padding":8}' -o subject.png
```

**Remote source.** With PIXMELD_REMOTE=1, use JSON objects for options and output. A portrait background can be another HTTPS asset under the top-level background field. The checked-in model provisioning instructions apply to AI methods.

```json
{"source":"https://assets.example.org/photo.jpg","options":{"cutout":{"model":"quality"},"trim":{"region":"largest","margin":8}},"output":{"format":"webp","lossless":true}}
```

**Multiple steps or durable work.** Submit the same operations in a recipe to /v1/render or /v1/jobs. For example, this produces the same processing as that remove-background request:

```json
{"version":1,"operations":[{"op":"remove-background.v1","cutout":{"model":"quality"},"trim":{"region":"largest","margin":8}}],"output":{"format":"webp","lossless":true}}
```

## Choosing mask and crop controls

- **remove-background** defaults to the fast AI model, one-pixel gap closing, and a crop around the largest subject. Set trim to null to retain the source frame, or set close_radius to zero to preserve all holes. The ordinary cutout operation and the Logo and Portrait presets default to zero closing.
- **close-mask** closes small gaps in the alpha channel by dilation followed by erosion with a disk of radius 1–5 source pixels. It retains soft transparency and leaves RGB channels untouched. For logos with intentional transparent lettering, start with closing disabled. When used in cutout, closing happens before erosion, feathering and levels.
- **trim** defaults to all visible pixels. The largest option selects the eight-connected region with the most nonzero-alpha pixels; equal areas use the first component in row-major order. It crops to that region’s bounding rectangle. Other visible pixels inside the rectangle remain. Margin retains available source pixels around the box (clipped at image edges); padding then adds a transparent border. A completely transparent largest-region input retains its source dimensions before padding. Portrait and Logo accept trim_region directly.
