# Using PixMeld from AI agents (MCP)

`pixmeld mcp` is a [Model Context Protocol](https://modelcontextprotocol.io) server for agents such as Claude Code, Claude Desktop and Cursor. The agent starts it on your machine and talks to it over stdio. Each tool reads an image from a local file, sends it to a PixMeld server over the HTTP API and writes the result to a local file, so the agent can work on the files in your folders while the processing runs on a PixMeld server, on the same machine or elsewhere.

It needs PixMeld 0.2.4 or later and a running PixMeld server: the [Docker quick start](../README.md#quick-start), `pixmeld serve`, or a [shared HTTPS server](../deploy/README.md#shared-https-server).

## Connect an agent

The `mcp` extra adds the MCP library. With [uv](https://docs.astral.sh/uv/), `uvx` runs the command without a separate install.

Claude Code:

```sh
claude mcp add pixmeld -- uvx --from "pixmeld[mcp]" pixmeld mcp
```

For a server that is not on `http://127.0.0.1:8000`, or that requires an API key:

```sh
claude mcp add pixmeld -e PIXMELD_URL=https://images.example.org -e PIXMELD_API_KEY=your-key \
  -- uvx --from "pixmeld[mcp]" pixmeld mcp
```

Claude Desktop, Cursor and other clients take the same command in their MCP configuration file:

```json
{
  "mcpServers": {
    "pixmeld": {
      "command": "uvx",
      "args": ["--from", "pixmeld[mcp]", "pixmeld", "mcp"],
      "env": {"PIXMELD_URL": "http://127.0.0.1:8000"}
    }
  }
}
```

If PixMeld is installed with `pipx install "pixmeld[ai,mcp]"`, the command is just `pixmeld mcp`. `pixmeld mcp --url URL` overrides `PIXMELD_URL`.

## Tools

| Tool | What it does |
|---|---|
| `run_task` | Runs one named task (remove-background, portrait, logo, enhance, resize, thumbnail, crop, flip, rotate, adjust, effect, trim, close-mask or canvas) with its options, the same as the [image endpoints](image-endpoints.md). |
| `render` | Runs a [recipe](usage.md) of one or more operations. |
| `server_status` | Shows whether the server is ready and which AI models it has. |
| `recipe_schema` | Returns the JSON Schema of every operation and option. |

`run_task` and `render` take `input_path` and `output_path`, and an optional `background_path` for operations that use an uploaded background. The extension of `output_path` (.png, .jpg, .webp or .gif) picks the output format unless the output settings name one. They do not replace an existing file unless the agent passes `overwrite: true`, and the output folder must exist. Each returns the saved path, format, size and byte count, plus a preview of the result up to 384 pixels wide, so the agent can look at what it made; `preview: false` leaves the preview out.

Relative paths resolve against the folder the agent started `pixmeld mcp` in, so prefer absolute paths. Error messages from the server, such as an invalid option or a missing model, reach the agent as tool errors it can act on.

## Security

The tools run with the permissions of the user running `pixmeld mcp`. They only upload files that are images or PDFs, so a misled agent cannot send other files, such as keys, to the server. They only write files with an image extension (.png, .jpg, .jpeg, .webp or .gif), never through a symlink, and never over an existing file unless the agent passes `overwrite: true`. Point `PIXMELD_URL` only at a server you trust, and use HTTPS for a server on another machine. Agents usually ask before running a tool that writes files; the tools declare that they change files.
