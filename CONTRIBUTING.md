# Contributing

Install uv and run `uv sync --locked --python 3.13`. PixMeld supports Python 3.12 to 3.14; the container uses 3.14. On Intel macOS, use 3.12 or 3.13 with the ai extra, because ONNX Runtime has no Python 3.14 build for that platform. Run `make test` and `make lint` before submitting a change. For inference changes, install the ai extra, provision the pinned model, and run the benchmark on both revisions.

## Run from a checkout

To build the image from source and try it with generated sample images:

```sh
docker compose up --build -d --wait
docker compose exec -T pixmeld python bench/fixtures.py /tmp/samples
docker compose cp pixmeld:/tmp/samples ./samples
curl --fail-with-body -sS http://localhost:8000/v1/render \
  -F file=@samples/photo.jpg -F 'recipe=<examples/thumbnail.json' -o thumbnail.jpg
```

For AI cutouts, run `docker compose exec pixmeld pixmeld model fetch` once. It verifies the model checksum and stores the model on the volume. Then remove the background from the sample portrait:

```sh
curl --fail-with-body -sS http://localhost:8000/v1/images/remove-background \
  -F file=@samples/portrait.png -o cutout.png
```

To run the service without Docker, with Python 3.12 to 3.14 on Linux or macOS:

```sh
uv sync --locked --python 3.13 --extra ai
uv run --no-sync pixmeld serve
```

`python scripts/readme_examples.py` regenerates the README's example images and `python scripts/batch_demo.py` reruns the speaker and sponsor demo with its timings.

## Changes

Public recipe names are versioned. Add a generated fixture and a pixel-, timing-, or state-based regression test when changing render behavior. Include output and measurement details for performance changes. Contributions are licensed under AGPL-3.0-only.
