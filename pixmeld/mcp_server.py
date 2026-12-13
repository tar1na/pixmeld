"""MCP server that lets AI agents run PixMeld on local image files.

`pixmeld mcp` speaks MCP over stdio. Each tool reads an image from a local path,
sends it to a PixMeld server over HTTP and writes the result to a local path, so
the server can run on this machine or elsewhere. PIXMELD_URL sets the server
(default http://127.0.0.1:8000) and PIXMELD_API_KEY its bearer key.

`pixmeld mcp --local` needs no server: it runs PixMeld's engine in this process.
Models are kept in ~/.pixmeld/models (or under PIXMELD_DATA) and are downloaded,
checked against their pinned SHA-256, the first time a tool needs them.
"""

import contextlib
import io
import json
import os
import sys
import threading
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Any, Literal

import urllib3
from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from PIL import Image as Picture
from pydantic import Field, ValidationError

from . import config as cfg
from .endpoints import TASKS
from .recipe import Output, Recipe

FORMATS = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp"}
FORMATS |= {".gif": "gif"}
PREVIEW = 384
TaskName = Literal[tuple(task.slug for task in TASKS)]
InputPath = Annotated[str, Field(description="Path of the source image file")]
OutputPath = Annotated[
    str,
    Field(
        description="Path to write the result to. Its extension (.png, .jpg, "
        ".webp or .gif) picks the format unless the output settings name one."
    ),
]
BackgroundPath = Annotated[
    str | None,
    Field(
        description="Optional background image file, for operations with "
        'background_asset "background"'
    ),
]
Overwrite = Annotated[bool, Field(description="Replace output_path if it exists")]
Preview = Annotated[
    bool, Field(description="Also return a small preview of the result")
]

INSTRUCTIONS = """PixMeld processes images: background removal,
portraits on a color or background image, logo cleanup, resizing, cropping, effects
and multi-step JSON recipes. Tools take local file paths and write the result to a
local file; prefer absolute paths. Use run_task for one operation and render for a
recipe of several. AI tasks (remove-background, portrait, enhance) need a model;
server_status shows which models are ready. Call recipe_schema for the full set of
operations and options."""


class Http:
    """A small client for the PixMeld HTTP API."""

    def __init__(self, url, key=None):
        self.url = url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.pool = urllib3.PoolManager(
            timeout=urllib3.Timeout(connect=10, read=600), retries=False
        )

    def request(self, method, path, fields=None):
        try:
            r = self.pool.request(
                method, self.url + path, fields=fields, headers=self.headers
            )
        except urllib3.exceptions.HTTPError as e:
            raise ToolError(
                f"cannot reach PixMeld at {self.url}: start it with `pixmeld serve` "
                "or set PIXMELD_URL"
            ) from e
        if r.status >= 400:
            try:
                detail = json.loads(r.data)["detail"]
            except (ValueError, KeyError, TypeError):
                detail = r.data[:300].decode(errors="replace")
            raise ToolError(f"PixMeld returned {r.status}: {detail}")
        return r.headers.get("content-type", ""), r.data


class Local:
    """Runs PixMeld's engine in this process, answering the same requests as Http."""

    def __init__(self):
        self.lock = threading.Lock()

    def request(self, method, path, fields=None):
        # The engine loads only here, so `pixmeld mcp` with a server stays light.
        from .engine import BadImage, render_result
        from .model_files import inspect_model
        from .pixels import ModelUnavailable

        if path == "/ready":
            models = {p: inspect_model(p)["verified"] for p in cfg.MODELS}
            body = {"ready": True, "mode": "local", "models": models}
            body["note"] = "missing models are downloaded the first time they are used"
            return "application/json", json.dumps(body).encode()
        if path == "/v1/recipe-schema":
            return "application/json", json.dumps(Recipe.model_json_schema()).encode()
        fields = fields or {}
        try:
            recipe = self.recipe(path, fields)
        except ValidationError as e:
            raise ToolError(f"invalid request: {e.errors()[0]['msg']}") from e
        data = fields["file"][1]
        background = fields["background"][1] if "background" in fields else None
        if any(len(b) > cfg.MAX_BYTES for b in (data, background) if b):
            raise ToolError("image exceeds byte limit")
        with self.lock:
            self.provide(recipe)
            try:
                result = render_result(data, recipe, background)
            except (BadImage, ModelUnavailable) as e:
                raise ToolError(str(e)) from e
        return "image/" + result.format, result.data

    @staticmethod
    def recipe(path, fields):
        if path == "/v1/render":
            return Recipe.model_validate_json(fields["recipe"])
        task = {t.slug: t for t in TASKS}[path.removeprefix("/v1/images/")]
        if "options" not in fields and task.required:
            raise ToolError(f"{task.slug} requires options; see recipe_schema")
        return Recipe(
            operations=[task.options.model_validate_json(fields.get("options", "{}"))],
            output=Output.model_validate_json(fields.get("output", "{}")),
        )

    @staticmethod
    def provide(recipe):
        """Download, once, the models this recipe needs."""
        from .cli import fetch_model
        from .model_files import inspect_model
        from .recipe import Cutout

        needed = set()
        for step in recipe.steps():
            if isinstance(step, Cutout) and step.method in ("ai", "adaptive"):
                needed.add(step.model)
                if step.precise:
                    needed.add("precise")
        for profile in sorted(needed):
            if not inspect_model(profile)["verified"]:
                # stdout carries the MCP conversation, so progress goes to stderr.
                with contextlib.redirect_stdout(sys.stderr):
                    try:
                        fetch_model(profile)
                    except (OSError, RuntimeError) as e:
                        raise ToolError(
                            f"could not download the {profile} model: {e}"
                        ) from e


def read(path, name):
    """Read an image or PDF; anything else never leaves this machine."""
    file = Path(path).expanduser().resolve()
    if not file.is_file():
        raise ToolError(f"{name} {file} is not a file")
    data = file.read_bytes()
    if not data.startswith(b"%PDF-"):
        try:
            Picture.open(io.BytesIO(data)).verify()
        except Exception as e:
            raise ToolError(f"{name} {file} is not an image or PDF") from e
    return file.name, data


def destination(path, overwrite):
    """Only image files are written, never through a symlink."""
    given = Path(path).expanduser()
    if given.is_symlink():
        raise ToolError(f"{given} is a symlink; write to a regular file")
    file = given.resolve()
    if file.suffix.lower() not in FORMATS:
        raise ToolError("give output_path a .png, .jpg, .webp or .gif extension")
    if file.exists() and not overwrite:
        raise ToolError(f"{file} exists; pass overwrite=true to replace it")
    if not file.parent.is_dir():
        raise ToolError(f"folder {file.parent} does not exist")
    return file


def settle(output, file):
    """Take the output format from the file extension unless it is set."""
    wanted = FORMATS[file.suffix.lower()]
    if "format" in output.model_fields_set and output.format != "auto":
        if wanted != output.format:
            raise ToolError(
                f"output format {output.format} does not match {file.suffix}"
            )
        return output
    return output.model_copy(update={"format": wanted})


def deliver(file, kind, data, preview):
    fmt = kind.removeprefix("image/")
    if FORMATS[file.suffix.lower()] != fmt:
        raise ToolError(f"server returned {fmt}, which does not match {file.suffix}")
    file.write_bytes(data)
    picture = Picture.open(io.BytesIO(data))
    summary = {
        "path": str(file),
        "format": fmt,
        "width": picture.width,
        "height": picture.height,
        "bytes": len(data),
    }
    content: list[Any] = [json.dumps(summary)]
    if preview:
        picture.seek(0)
        small = picture.convert("RGBA")
        small.thumbnail((PREVIEW, PREVIEW))
        buf = io.BytesIO()
        small.save(buf, "PNG")
        content.append(Image(data=buf.getvalue(), format="png"))
    return content


def build(http: Http | Local) -> MCPServer:
    server = MCPServer(
        "pixmeld",
        instructions=INSTRUCTIONS,
        version=version("pixmeld"),
        website_url="https://github.com/tar1na/pixmeld",
    )
    looks = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    writes = ToolAnnotations(readOnlyHint=False, openWorldHint=False)

    def files(input_path, background_path):
        fields = {"file": read(input_path, "input_path")}
        if background_path:
            fields["background"] = read(background_path, "background_path")
        return fields

    @server.tool(annotations=looks)
    def server_status() -> dict:
        """Check that the PixMeld server is ready and which AI models it has."""
        _, body = http.request("GET", "/ready")
        return json.loads(body)

    @server.tool(annotations=looks)
    def recipe_schema() -> dict:
        """The JSON Schema of a recipe: every operation, its options and outputs."""
        _, body = http.request("GET", "/v1/recipe-schema")
        return json.loads(body)

    @server.tool(annotations=writes, structured_output=False)
    def run_task(
        task: Annotated[TaskName, Field(description="The operation to run")],
        input_path: InputPath,
        output_path: OutputPath,
        options: Annotated[
            dict[str, Any] | None,
            Field(
                description="Options for the task, as in the matching recipe "
                "operation without its op field. resize, crop, rotate and effect "
                "require options; see recipe_schema."
            ),
        ] = None,
        output: Annotated[
            Output | None, Field(description="Format and quality settings")
        ] = None,
        background_path: BackgroundPath = None,
        overwrite: Overwrite = False,
        preview: Preview = True,
    ) -> list:
        """Run one PixMeld operation on a local image and save the result.

        Tasks: remove-background, portrait, logo, enhance, resize, thumbnail,
        crop, flip, rotate, adjust, effect, trim, close-mask and canvas.
        """
        file = destination(output_path, overwrite)
        fields = files(input_path, background_path)
        if options is not None:
            fields["options"] = json.dumps(options)
        settled = settle(output or Output(), file)
        fields["output"] = settled.model_dump_json(exclude_defaults=False)
        kind, data = http.request("POST", f"/v1/images/{task}", fields)
        return deliver(file, kind, data, preview)

    @server.tool(annotations=writes, structured_output=False)
    def render(
        input_path: InputPath,
        output_path: OutputPath,
        recipe: Annotated[
            Recipe, Field(description="Operations to run in order, and the output")
        ],
        background_path: BackgroundPath = None,
        overwrite: Overwrite = False,
        preview: Preview = True,
    ) -> list:
        """Run a recipe of one or more operations on a local image and save it."""
        file = destination(output_path, overwrite)
        fields = files(input_path, background_path)
        recipe = recipe.model_copy(update={"output": settle(recipe.output, file)})
        fields["recipe"] = recipe.model_dump_json()
        kind, data = http.request("POST", "/v1/render", fields)
        return deliver(file, kind, data, preview)

    return server


def main(url=None, local=False):
    if local:
        # Agents start this in any folder, so models live in one place per user.
        os.environ.setdefault("PIXMELD_DATA", str(Path.home() / ".pixmeld"))
        build(Local()).run()
        return
    url = url or os.environ.get("PIXMELD_URL", "http://127.0.0.1:8000")
    build(Http(url, os.environ.get("PIXMELD_API_KEY"))).run()
