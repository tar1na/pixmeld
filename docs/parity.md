# Original API capability map

Reference source: image-processing at 0ab20d3. PixMeld comparison release: 8c37ae1. All examples below are operations inside the same v1 recipe. Submit them to /v1/render or /v1/jobs. Upload and URL variants use the same executor. JSON URLs require the remote-fetch setting; multipart uploads work offline.

| Original operation or control | PixMeld expression | Acceptance reference |
|---|---|---|
| Resize fixed dimensions, maximum width and/or height; thumbnail | resize with stretch, or contain with either or both dimensions and shrink_only=true | 60 × 30 source, one-axis and oversized bounds; PNG and JPEG fast path |
| Coordinate crop, rotate with optional expand, flip horizontal/vertical/both | crop, rotate.expand, flip; chain two flips for both axes | Operation coverage, orientation and bounds tests |
| Grayscale, invert, gaussian blur, contrast, brightness, lighten, opacity | effect or adjust; lighten is additive in normalized RGB units, brightness is multiplicative | RGBA colors and unchanged alpha; lossless pixel test |
| Enhance, enhance-wand, advanced-filter (including URL versions) | [Photo](../examples/photo.v1.json), [detail](../examples/detail.v1.json), [denoise and local contrast](../examples/denoise.v1.json), or [edge outlines](../examples/edge-outline.json) | Faded, original, and noisy dark variants of the Powell photograph; see quality report |
| AI remove-background; dark-subject enhancement, edge detection, aggressiveness, crop and crop margin | cutout with fast/quality model, enhance_contrast, enhance_edges, black/white levels and shrink; append trim with padding | Real portrait references, model tests and HTTP container check |
| Logo detection, color key, fuzz, ML override and existing alpha | cutout auto, adaptive, chroma, ai or alpha; color and tolerance | Flat, transparent and variable borders; preserve original colors and holes |
| Logo shrink, blur, levels and supersampling; preserve canvas, crop, margin | cutout shrink/feather/black/white/supersample; logo.v1 trim and padding, or trim and pad primitives | Small lettering, independent padding, supersampling limits |
| Original, grayscale, solid white/black logo | logo.v1 then optional grayscale; set logo color to white, black or another RGBA color | Alpha and hole preservation; WebP lossless round trip |
| Portrait placement, mirror, subject scale, headroom, source-derived dimensions and margins | portrait.v1 with flip_portrait and layout; dimensions can be pixels, source or aspect | Pixel bounds, mirrored colors, original dimensions after trim |
| Cropped shoulders, torso/bottom cleanup | left-out/right-out with shoulder_crop; clean_lower_edge removes detached specks below a gap | Synthetic connected torso and detached lower speck; default keeps full subject |
| Background color or image, fit, opacity, blur, tint | layout background and background_asset with background_fit, background_opacity, background_blur, background_tint | Color samples isolate background from subject |
| Shadow color, opacity, offset, angle, spread and blur | structured shadow; express direction and distance with dx and dy, spread and blur in pixels | Shadow offset, opacity, alpha bounds; boolean shorthand still supported |
| Auto output, JPEG quality and lossless PNG/WebP | output.format auto chooses JPEG for opaque or PNG for transparent output; output.quality; WebP lossless=true | Match byte signature, MIME type and filename for sync and stored results |
| Animated GIF and PDF input | GIF output applies recipe to every frame, preserving timing and loop; PDF input renders page one | Multi-frame timing, two-page PDF with oversized unused second page |
| Browser callers, health and interactive API docs | Explicit CORS origins, /health, /ready, OpenAPI and /v1/recipe-schema | Preflight, generated TS client, Docker CI |

The previous README mentioned upload-only and global file-list routes without handlers. PixMeld exposes authenticated job results. The old model request field used an already-initialized deployment model; PixMeld validates and honors each requested profile. The original ML configuration mentioned additional rembg models. This release intentionally supports the two verified U²-Net profiles. Input metadata is stripped after honoring orientation and color profiles. Preserving arbitrary source metadata, old URLs, and exact library-specific filter output are outside this clean fork’s rendering contract.
