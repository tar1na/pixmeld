# PixMeld for Claude Code

This plugin lets Claude edit images on your machine with [PixMeld](https://github.com/tar1na/pixmeld): remove backgrounds from product photos, turn logos into transparent PNGs for light and dark pages, frame speaker portraits, resize and convert files, or run a JSON recipe of several steps. Nothing is sent to an image service and no API key is needed.

It needs [uv](https://docs.astral.sh/uv/), which starts PixMeld's MCP server in local mode with `uvx`. The first time a task needs an AI model, PixMeld downloads it from its pinned source to `~/.pixmeld/models` (or `PIXMELD_DATA`) and checks its SHA-256 before use. After that it works offline.

## Install

```
/plugin marketplace add tar1na/pixmeld
/plugin install pixmeld@pixmeld
```

Then ask Claude, for example, to cut out the product photos in a folder and save transparent PNGs in a new folder.

## Data

The server reads only the image and PDF files you ask Claude to process and writes only image files, never through a symlink and never over an existing file unless asked. It sends no data anywhere; its only network access is the one-time model downloads.

PixMeld is open source under AGPL-3.0. See [docs/mcp.md](https://github.com/tar1na/pixmeld/blob/main/docs/mcp.md) for the tools and options.
