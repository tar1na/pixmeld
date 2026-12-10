# Portrait quality comparison

Four real portraits were evaluated with reference masks independent of the three renderers. PixMeld fast uses u2netp; quality uses the full u2net. The original service used its full u2net session and default mask refinement; automatic cropping was disabled to keep coordinates comparable. See [fixture provenance](corpus/README.md) and [raw results](results/portrait-quality.json).

| Image | Fast IoU / boundary F1 | Quality IoU / boundary F1 | Original IoU / boundary F1 |
|---|---:|---:|---:|
| Daley, dark suit | .994 / .957 | .891 / .821 | .597 / .743 |
| Harris, hair against textured background | .992 / .932 | .991 / .950 | .980 / .766 |
| Joplin, oval photographic mount | .992 / 1.000 | .995 / 1.000 | .994 / 1.000 |
| Powell, glasses and flag | .773 / .647 | .802 / .735 | .801 / .685 |
| Mean | **.938 / .884** | **.920 / .876** | **.843 / .799** |

Foreground intersection-over-union measures agreement after thresholding alpha at 128. Boundary F1 measures precision and recall of outline pixels within a two-pixel square tolerance. The mean gives each image equal weight. Three inputs are composites using published cutout alpha, and one is an original scene with a hand-traced outline. This is a regression set, not a population-wide ranking.

Inspection on light and dark canvases showed that full U²-Net retained more of the dark jacket than the original service on Daley; the lightweight model retained the most. Full U²-Net improved the hair boundary on Harris and the person boundary on Powell. All three kept some of the flag on Powell. The Joplin outline follows the photographic mount. Choose the profile from representative production images. The default remains fast.

## Reproduce

```sh
uv sync --locked --extra ai --python 3.11
uv run --no-sync pixmeld model fetch fast
uv run --no-sync pixmeld model fetch quality
uv run --no-sync python bench/quality.py --sheet /tmp/pixmeld-portraits.jpg
uv run --no-sync python bench/enhancement.py /tmp/pixmeld-enhancements.jpg
```

For three-way comparisons, pass `--original http://127.0.0.1:PORT` to either script with the original 0ab20d3 API running. Set REMBG_MODEL=u2net on the original. The portrait sheet labels both background colors for each model.

[View the portrait comparison on light and dark backgrounds](results/portraits.jpg).

The [enhancement comparison](results/enhancements.jpg) includes the original ImageMagick and OpenCV pipelines, run from the reference checkout. The baseline used Wand 0.7.3 with a native ImageMagick library and the wand.image module preloaded. Each row uses the same source bytes across implementations. The photo recipe and original basic enhancement retained similar skin and clothing tones. The new detail and denoise recipes retained portrait colors on the textured suit and in noisy shadows. Both original advanced pipelines produced dark outlines on these inputs. Use the separate [edge-outline recipe](../examples/edge-outline.json) when that graphic effect is desired.
