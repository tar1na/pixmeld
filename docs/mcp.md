# Using PixMeld from AI agents (MCP)

`pixmeld mcp` is a [Model Context Protocol](https://modelcontextprotocol.io) server for agents such as Claude Code, Claude Desktop, Codex and Grok Build. The agent starts it on your machine and talks to it over stdio. Each tool reads an image from a local file and writes the result to a local file, so the agent can work on the files in your folders.

It works in two ways:

- **On your machine, with no server:** `pixmeld mcp --local` runs PixMeld's image engine inside the MCP process. The first time a task needs a model, it is downloaded to `~/.pixmeld/models` (or under `PIXMELD_DATA`) and checked against its pinned SHA-256; later calls reuse it. This needs PixMeld 0.3.2 or later.
- **Through a PixMeld server:** `pixmeld mcp` sends each image to a server over the HTTP API, on this machine or elsewhere: the [Docker quick start](../README.md#quick-start), `pixmeld serve`, or a [shared HTTPS server](../deploy/README.md#shared-https-server). `PIXMELD_URL` sets the server (default `http://127.0.0.1:8000`) and `PIXMELD_API_KEY` its key.

## Install

[uv](https://docs.astral.sh/uv/) installs PixMeld and the Python it needs. On a Mac or Linux:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
uv tool install --python 3.13 pixmeld
```

On Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv tool install --python 3.13 pixmeld
```

Open a new terminal afterwards so the `pixmeld` command is found. `uv tool dir --bin` prints the folder it is in, which desktop apps need below.

## Connect an agent

### Claude Code

```sh
claude mcp add pixmeld -- pixmeld mcp --local
```

Or add the PixMeld plugin, which needs only [uv](https://docs.astral.sh/uv/) and starts PixMeld with `uvx`:

```
/plugin marketplace add tar1na/pixmeld
/plugin install pixmeld@pixmeld
```

### Codex

```sh
codex mcp add pixmeld -- pixmeld mcp --local
```

This writes the server to `~/.codex/config.toml`, which you can also edit directly:

```toml
[mcp_servers.pixmeld]
command = "pixmeld"
args = ["mcp", "--local"]
```

### Grok Build

```sh
grok mcp add pixmeld -- pixmeld mcp --local
```

This writes the server to `~/.grok/config.toml` in the same `[mcp_servers.pixmeld]` form as Codex. Grok Build also picks up servers you have already added for Claude Code or Cursor.

### Claude Desktop and other apps

Apps configured with a JSON file take the same command. Desktop apps do not see the folders your terminal adds to `PATH`, so give the full path that `uv tool dir --bin` prints. For Claude Desktop the file is `~/Library/Application Support/Claude/claude_desktop_config.json` on a Mac and `%APPDATA%\Claude\claude_desktop_config.json` on Windows; restart the app after editing it.

```json
{
  "mcpServers": {
    "pixmeld": {
      "command": "/Users/you/.local/bin/pixmeld",
      "args": ["mcp", "--local"]
    }
  }
}
```

On Windows it is like `C:\Users\you\.local\bin\pixmeld.exe`, written with doubled backslashes inside JSON: `"C:\\Users\\you\\.local\\bin\\pixmeld.exe"`.

### Using a PixMeld server instead

Leave out `--local` and give the server's address, and its key if it requires one:

```sh
claude mcp add pixmeld -e PIXMELD_URL=https://images.example.org -e PIXMELD_API_KEY=your-key \
  -- pixmeld mcp
codex mcp add pixmeld --env PIXMELD_URL=https://images.example.org --env PIXMELD_API_KEY=your-key \
  -- pixmeld mcp
```

In Grok Build's `~/.grok/config.toml`, and in JSON files, set the same two variables under `env`. `pixmeld mcp --url URL` also overrides `PIXMELD_URL`. Without installing anything, `uvx pixmeld mcp` runs the server mode from a fresh environment each time, and `uvx pixmeld mcp --local` the local mode (PixMeld 0.3.3 or later).

## Tools

| Tool | What it does |
|---|---|
| `run_task` | Runs one named task (remove-background, portrait, logo, enhance, resize, thumbnail, crop, flip, rotate, adjust, effect, trim, close-mask or canvas) with its options, the same as the [image endpoints](image-endpoints.md). |
| `run_recipe` | Runs a [recipe](usage.md) of one or more operations on one image. |
| `run_batch` | Runs one recipe on up to 50 images and saves each result in a folder. |
| `inspect_image` | Reads an image's format, size, alpha channel and byte count, with a preview. |
| `get_status` | Shows whether PixMeld is ready and which AI models it has. |
| `get_recipe_schema` | Returns the JSON Schema of every operation and option. |

`run_task` and `run_recipe` take `input_path` and `output_path`, and an optional `background_path` for operations that use an uploaded background. The extension of `output_path` (.png, .jpg, .webp or .gif) picks the output format unless the output settings name one. They do not replace an existing file unless the agent passes `overwrite: true`, and the output folder must exist. Each returns the saved path, format, size and byte count, plus a preview of the result up to 384 pixels wide, so the agent can look at what it made; `preview: false` leaves the preview out.

`run_batch` takes `input_paths`, a list of up to 50 files, and `output_dir`, a folder that exists. Each result is saved under its input's name, as PNG unless the recipe's output names JPEG, WebP or GIF (`auto` also gives PNG): `photos/anna.jpg` becomes `anna.png` in `output_dir`. Existing files are kept unless the agent passes `overwrite: true`, and a result never replaces its own source file, so save to another folder than the one the images are in. It refuses a list in which two inputs would get the same name. A file that fails, for example because it is not an image or its result already exists, is reported with its error and the others are still saved. The tool returns the number saved and failed and one entry per input, without previews, and reports progress after each image to clients that ask for it.

`inspect_image` takes a `path` and returns the format, width, height, whether the file has an alpha channel, the number of frames and the byte count, plus a preview unless `preview: false`. Width and height are given after EXIF rotation, which is how crop and the other operations see the image. It reads the file on your machine and never contacts a server.

Relative paths resolve against the folder the agent started `pixmeld mcp` in, so prefer absolute paths. Error messages from the server, such as an invalid option or a missing model, reach the agent as tool errors it can act on.

Before PixMeld 0.5.0 there were four tools, three of them under other names: `run_recipe` was `render`, `get_status` was `server_status` and `get_recipe_schema` was `recipe_schema`. If a saved prompt or a permission rule names an old tool, change it to the new name.

## Security

The tools run with the permissions of the user running `pixmeld mcp`. With `--local`, images never leave your machine; only the models are downloaded, from the pinned addresses in PixMeld's configuration. They only accept files that are images or PDFs, and `run_batch` only the files the agent lists, never a whole folder, so a misled agent cannot send other files, such as keys, to the server. They only write files with an image extension (.png, .jpg, .jpeg, .webp or .gif), never through a symlink, and never over an existing file unless the agent passes `overwrite: true`; `run_batch` never writes over a source file. Point `PIXMELD_URL` only at a server you trust, and use HTTPS for a server on another machine. Agents usually ask before running a tool that writes files; the tools declare that they change files.
