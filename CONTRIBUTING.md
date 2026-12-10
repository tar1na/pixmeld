# Contributing

Install uv and run `uv sync --locked --python 3.11`. Run `make test` and `make lint` before submitting a change. For inference changes, install the ai extra, provision the pinned model, and run the benchmark on both revisions.

Public recipe names are versioned. Add a generated fixture and a pixel-, timing-, or state-based regression test when changing render behavior. Include output and measurement details for performance changes. Contributions are licensed under AGPL-3.0-only.
