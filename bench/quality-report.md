# Portrait quality comparison

Four real portraits were evaluated with reference masks independent of the renderers. PixMeld's portrait model is MODNet, the default for `portrait.v1`; fast uses u2netp and quality the full u2net. The original service used its full u2net session and default mask refinement; automatic cropping was disabled to keep coordinates comparable. See [fixture provenance](corpus/README.md) and [raw results](results/portrait-quality.json).

| Image | Portrait IoU / boundary F1 | Fast IoU / boundary F1 | Quality IoU / boundary F1 | Original IoU / boundary F1 |
|---|---:|---:|---:|---:|
| Daley, dark suit | .998 / 1.000 | .994 / .957 | .891 / .821 | .597 / .743 |
| Harris, hair against textured background | .994 / .944 | .992 / .932 | .991 / .950 | .980 / .766 |
| Powell, glasses and flag | .961 / .862 | .773 / .647 | .802 / .735 | .801 / .685 |
| Mean of the three people | **.984 / .935** | **.920 / .845** | **.895 / .835** | **.793 / .731** |
| Joplin, oval photographic mount | .917 / .698 | .992 / 1.000 | .995 / 1.000 | .994 / 1.000 |

Foreground intersection-over-union measures agreement after thresholding alpha at 128. Boundary F1 measures precision and recall of outline pixels within a two-pixel square tolerance. The mean gives each image equal weight. Three inputs are composites using published cutout alpha, and one is an original scene with a hand-traced outline. This is a regression set, not a population-wide ranking.

The Joplin reference outlines the oval photographic mount, not the man in it. The portrait model is trained on people, so it cuts out the person and leaves fragments of the patterned background beside the mount; the u2net models keep the mount. Across all four images the means are .967 / .876 for portrait, .938 / .884 for fast and .920 / .876 for quality.

Inspection on light and dark canvases showed the portrait model removing the flag behind Powell, which both u2net models keep, apart from a small red fragment at the lower left. On full-resolution versions of the Daley and Harris references (844 × 1160 and 1092 × 1092), composited on the patterned background and on a photographed rooftop, the portrait model's mean alpha error along the outline was about 23 levels out of 255, against about 40 for both u2net models.

The portrait model only knows people. On a product photo or a logo it keeps random patches, so `remove-background.v1` and other cutouts default to fast, and `portrait.v1` defaults to portrait. Set the cutout's model to fast or quality to use u2net for a portrait.

On the Intel Mac described in the [benchmark report](README.md), one portrait model inference on a 1200 × 800 photo took 871 ms on one thread, against 593 ms for fast and 1,363 ms for quality. Peak process memory was about 0.7 GB, against 0.76 GB for fast and 1.37 GB for quality.

## Reproduce

```sh
uv sync --locked --extra ai --python 3.13
uv run --no-sync pixmeld model fetch
uv run --no-sync pixmeld model fetch quality
uv run --no-sync python bench/quality.py --sheet /tmp/pixmeld-portraits.jpg
uv run --no-sync python bench/enhancement.py /tmp/pixmeld-enhancements.jpg
```

For three-way comparisons, pass `--original http://127.0.0.1:PORT` to either script with the original 0ab20d3 API running. Set REMBG_MODEL=u2net on the original. The portrait sheet labels both background colors for each model.

[View the portrait comparison on light and dark backgrounds](results/portraits.jpg).

The [enhancement comparison](results/enhancements.jpg) includes the original ImageMagick and OpenCV pipelines, run from the reference checkout. The baseline used Wand 0.7.3 with a native ImageMagick library and the wand.image module preloaded. Each row uses the same source bytes across implementations. The photo recipe and original basic enhancement retained similar skin and clothing tones. The new detail and denoise recipes retained portrait colors on the textured suit and in noisy shadows. Both original advanced pipelines produced dark outlines on these inputs. Use the separate [edge-outline recipe](../examples/edge-outline.json) when that graphic effect is desired.
