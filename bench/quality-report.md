# Portrait quality comparison

Four real portraits were evaluated with reference masks independent of the renderers. PixMeld's portrait model is ormbg, the default for `portrait.v1`; portrait-fast is MODNet; fast uses u2netp and quality the full u2net. The original service used its full u2net session and default mask refinement; automatic cropping was disabled to keep coordinates comparable. The scores below are each model's own mask, before PixMeld's edge refinement. See [fixture provenance](corpus/README.md) and [raw results](results/portrait-quality.json).

| Image | Portrait IoU / boundary F1 | Portrait-fast | Fast | Quality | Original |
|---|---:|---:|---:|---:|---:|
| Daley, dark suit | .998 / .994 | .998 / 1.000 | .994 / .957 | .891 / .821 | .597 / .743 |
| Harris, hair against textured background | .998 / .997 | .994 / .944 | .992 / .932 | .991 / .950 | .980 / .766 |
| Powell, glasses and flag | .989 / .962 | .961 / .862 | .773 / .647 | .802 / .735 | .801 / .685 |
| Mean of the three people | **.995 / .984** | **.984 / .935** | **.920 / .845** | **.895 / .835** | **.793 / .731** |
| Joplin, oval photographic mount | .992 / 1.000 | .917 / .698 | .992 / 1.000 | .995 / 1.000 | .994 / 1.000 |

Foreground intersection-over-union measures agreement after thresholding alpha at 128. Boundary F1 measures precision and recall of outline pixels within a two-pixel square tolerance. The mean gives each image equal weight. Three inputs are composites using published cutout alpha, and one is an original scene with a hand-traced outline. This is a regression set, not a population-wide ranking.

The Joplin reference outlines the oval photographic mount, not the man in it. ormbg and the u2net models keep the mount; MODNet, trained on people, cuts out the person and leaves fragments of the patterned background beside it. Both portrait models removed most of the flag behind Powell, which the u2net models keep. The portrait models only know people, so `remove-background.v1` and other cutouts default to fast. Set the cutout's model to portrait-fast, fast or quality to use another model for a portrait.

On the Intel Mac described in the [benchmark report](README.md), one model inference on a 1200 × 800 photo took 3.5 s on one thread for portrait, 0.7 s for portrait-fast, 0.55 s for fast and 1.2 s for quality.

## Edge refinement

After the model's mask, AI cutouts re-estimate alpha in a band around its edge with closed-form matting. The band is 0.5% of the long side on each side; a wider band of 1.5% made every model worse in testing. Thresholded scores barely change, so the table gives the mean alpha error along the true outline, out of 255, over the six soft-edged cases: Daley and Harris from the corpus and at full resolution (844 × 1160 and 1092 × 1092) on the patterned background and on a photographed rooftop.

| Model | Edge error, mask only | With edge refinement |
|---|---:|---:|
| portrait (ormbg) | 12.4 | 11.8 |
| portrait-fast (MODNet) | 19.0 | 14.4 |
| fast (u2netp) | 36.4 | 23.2 |

The refinement matches pymatting's closed-form matting to within 0.0005 alpha on average. It took about 1.1 s per megapixel on one thread; photos above 1.5 MP are refined at that size inside the band.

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
