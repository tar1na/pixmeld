# PixMeld compared with similar tools

PixMeld was run against three other self-hosted background removers on the same inputs, each through its own released code: rembg 2.0.92, a Python library and CLI; bgone 0.6.0, a Rust CLI for solid backgrounds; and pixel at commit e15ca25, a Node.js tool whose logo and smooth-background cutouts run locally. PixMeld's portrait rows were re-measured after its portrait model became ormbg and edge refinement became the default for AI cutouts; the other tools' rows are from the first run. [Raw results](results/tools.json).

All runs used an Intel Core i9-9880H Mac with 32 GiB of RAM, macOS 15 and one CPU thread per tool, which is PixMeld's default. Times are medians of warm runs. They describe this machine; repeat them on your own hardware before sizing anything.

## Portraits

The inputs and reference masks are the [portrait corpus](corpus/README.md), scored as in the [portrait quality report](quality-report.md): foreground IoU after thresholding alpha at 128, and boundary F1 within two pixels. The mean covers the three people. The Joplin reference outlines an oval photographic mount rather than the person, so models trained on people score lower there by design. Times are for one 1200 × 800 photo: PixMeld's cover its AI cutout, the model's mask followed by edge refinement, and rembg's cover its `remove` call, which also applies the mask.

| Tool and model | Mean IoU, three people | Mean boundary F1 | Powell IoU, flag behind him | Joplin IoU, oval mount | Time per photo | Model file |
|---|---:|---:|---:|---:|---:|---:|
| PixMeld portrait (ormbg) | .995 | .985 | .989 | .988 | 4.49 s | 176 MB |
| PixMeld portrait-fast (MODNet) | .984 | .935 | .960 | .920 | 1.84 s | 26 MB |
| PixMeld fast (u2netp) | .921 | .846 | .774 | .991 | 1.91 s | 4.6 MB |
| PixMeld quality (u2net) | .897 | .834 | .803 | .987 | 2.48 s | 176 MB |
| rembg u2net (its default) | .895 | .835 | .802 | .995 | 1.20 s | 176 MB |
| rembg u2net_human_seg | .985 | .894 | .969 | .984 | 1.20 s | 176 MB |
| rembg isnet-general-use | .994 | .971 | .990 | .870 | 3.35 s | 179 MB |
| rembg birefnet-portrait | .995 | .990 | .989 | .663 | 36.95 s | 973 MB |

PixMeld's portrait cutout matched the most accurate model here, rembg's birefnet-portrait, on IoU, came within .005 of its boundary F1, and took an eighth of its time per photo. About 1.1 s of each PixMeld time is edge refinement, which mainly lowers the alpha error along the outline (see the [portrait quality report](quality-report.md)); IoU and boundary F1 threshold alpha at 128 and barely register it. rembg's default u2net and PixMeld's quality profile use the same model file and input convention and gave the same masks before refinement. With four reference images this is a regression check, not a ranking across all photographs.

### Licenses of the stronger models

rembg's isnet-general-use and birefnet-portrait are not used in PixMeld because their weights lack a clear license for commercial use. IS-Net's repository (xuebinqin/DIS) applies Apache-2.0 to its "code and evaluation metric"; the `isnet-general-use` weights have no license of their own and were trained on the DIS5K dataset, whose terms of use allow only "non-commercial use in research or educational purpose" and forbid commercial use "even after copying, editing, processing or any operations of this database". BiRefNet's code is MIT; its portrait model was trained on the P3M-10k and humans datasets, whose terms were not reviewed here. rembg's MIT license covers its own code, not the weight files it downloads. PixMeld's models are released by their authors under Apache-2.0: u2netp and u2net from the U²-Net project, ormbg, MODNet, and SAM 2.1 for the optional precise mode. Some of them were trained partly on research-only datasets, as listed in [THIRD_PARTY.md](../THIRD_PARTY.md).

## Logos

Logos need exact transparency, so they were generated: five logos drawn with Pillow at four times the size and reduced, giving true soft edges, alpha and colors. They are a one-color mark with text, a two-color mark, hairlines and small text, a gradient with a soft drop shadow, and a pale logo. Each was placed on solid white, cream, gray, navy and red where readable, and saved as PNG, JPEG at quality 85 and JPEG at quality 60 with noise. Each was also placed on two simulated paper scans with grain and uneven light. That makes 76 images of 1000 × 600.

- **Edge error:** the mean alpha error, out of 255, in a band around the true outline.
- **Fringe:** the mean color error along that band and inside the logo when the result is placed on light and on dark backgrounds, against the true logo on the same backgrounds. It shows halos left from the old background.
- **Background left:** the share of true background with alpha above 8.
- **Logo lost:** the share of the fully opaque logo that came out below half alpha.

Times are for one 1000 × 600 PNG; bgone's include starting its process, because it is a command-line tool.

| Tool | IoU | Edge error | Fringe | Background left | Logo lost | Time per logo |
|---|---:|---:|---:|---:|---:|---:|
| PixMeld logo cutout | .955 | 14.2 | 4.8 | 0.16% | 0.20% | 47 ms |
| pixel smooth | .890 | 23.4 | 7.9 | 0.16% | 0.78% | 103 ms |
| bgone with `--fg auto` | .852 | 26.7 | 14.9 | 5.8% | 6.2% | 114 ms |
| bgone | .749 | 37.2 | 20.0 | 14.2% | 11.1% | 179 ms |
| pixel logo | .647 | 60.6 | 19.7 | 4.2% | 0.04% | 137 ms |

| Edge error by input | PNG | JPEG 85 | JPEG 60 with noise | Paper scan |
|---|---:|---:|---:|---:|
| PixMeld logo cutout | 8.4 | 13.7 | 16.2 | 24.0 |
| pixel smooth | 18.5 | 22.1 | 25.5 | 32.1 |
| bgone with `--fg auto` | 12.7 | 27.7 | 34.8 | 37.4 |
| bgone | 17.8 | 32.2 | 55.2 | 51.0 |
| pixel logo | 52.8 | 57.9 | 63.6 | 77.6 |

bgone makes every pixel as transparent as the colors allow. A pale logo on a light background therefore comes out partly see-through, and JPEG noise and paper grain stay behind as a faint haze. pixel's logo mode removes only background connected to the image border, so the holes in letters such as O stay opaque, and its edges are mostly hard. PixMeld keys out the background color, then estimates the outer edge from the blend between the background and the nearest logo color. The generated set is drawn, not photographed. On the four logos in PixMeld's [demo](../docs/images/demo/) and a scanned logo, bgone also left the paper grain and JPEG noise as a haze that shows on a dark background.

## Reproduce

Install each tool where it runs, then run the comparison from PixMeld's environment. Leave a tool's option out to skip it.

```sh
uv sync --locked --extra ai --python 3.13
uv run --no-sync pixmeld model fetch
uv run --no-sync pixmeld model fetch quality

# rembg in its own environment. On an Intel Mac, numba 0.62.1 and llvmlite 0.45.1 are
# the last releases with wheels; rembg needs them only for alpha matting.
uv venv /tmp/rembg-env --python 3.13
VIRTUAL_ENV=/tmp/rembg-env uv pip install "rembg[cpu]==2.0.92"

# bgone, built from crates.io
cargo install bgone --version 0.6.0 --locked --root /tmp/bgone

# pixel: its logo engine and the image library it imports
git clone https://github.com/tszaks/pixel /tmp/pixel-src
mkdir /tmp/pixel && cp /tmp/pixel-src/lib/background-engine.mjs /tmp/pixel/
(cd /tmp/pixel && echo '{"type":"module"}' > package.json && npm install --ignore-scripts sharp@0.34.5)

uv run --no-sync python bench/compare_tools.py \
  --rembg-python /tmp/rembg-env/bin/python --rembg-models /tmp/rembg-models \
  --bgone /tmp/bgone/bin/bgone --pixel /tmp/pixel
```

rembg downloads about 1.5 GB of models on first use. birefnet-portrait takes most of the run time.
