"""MCP server that lets AI agents run PixMeld on local image files.

`pixmeld mcp` speaks MCP over stdio. Each tool reads an image from a local path,
sends it to a PixMeld server over HTTP and writes the result to a local path, so
the server can run on this machine or elsewhere. PIXMELD_URL sets the server
(default http://127.0.0.1:8000) and PIXMELD_API_KEY its bearer key.

`pixmeld mcp --local` needs no server: it runs PixMeld's engine in this process.
Models are kept in ~/.pixmeld/models (or under PIXMELD_DATA) and are downloaded,
checked against their pinned SHA-256, the first time a tool needs them.
"""

import asyncio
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
from mcp.server.mcpserver import Context, Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from PIL import Image as Picture
from PIL import ImageOps
from pydantic import Field, ValidationError

from . import config as cfg
from .endpoints import TASKS
from .recipe import Output, Recipe

FORMATS = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp"}
FORMATS |= {".gif": "gif"}
PREVIEW = 384
MAX_BATCH = 50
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
local file; prefer absolute paths. Use run_task for one operation, run_recipe for
several steps on one image and run_batch for the same recipe on many images.
inspect_image shows an image's size and a preview. AI tasks (remove-background,
portrait, enhance) need a model; get_status shows which models are ready. Call
get_recipe_schema for the full set of operations and options."""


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
            raise ToolError(f"{task.slug} requires options; see get_recipe_schema")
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


def thumbnail(picture):
    small = picture.convert("RGBA")
    small.thumbnail((PREVIEW, PREVIEW))
    buf = io.BytesIO()
    small.save(buf, "PNG")
    return Image(data=buf.getvalue(), format="png")


def save(file, kind, data):
    """Write a result and describe it."""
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
    return picture, summary


def deliver(file, kind, data, preview):
    picture, summary = save(file, kind, data)
    content: list[Any] = [json.dumps(summary)]
    if preview:
        picture.seek(0)
        content.append(thumbnail(picture))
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
    def get_status() -> dict:
        """Check that PixMeld is ready and which AI models it has.

        Returns whether it is ready and, for each model, whether it is downloaded
        and verified. Call it before the first AI task (remove-background,
        portrait, enhance), or when run_task, run_recipe or run_batch fails, to
        see whether a model is missing or the server cannot be reached. It
        changes nothing. In local mode a missing model is downloaded the first
        time a task needs it.
        """
        _, body = http.request("GET", "/ready")
        return json.loads(body)

    @server.tool(annotations=looks)
    def get_recipe_schema() -> dict:
        """Get the JSON Schema of a recipe: every operation, its options and outputs.

        Call it before writing a recipe for run_recipe or run_batch, or options
        for run_task, when you do not know the operation and option names, their
        defaults or their limits. Options for run_task are the matching
        operation's fields without op. The schema is the same for every call in
        a session, so one call is enough. It reads no files and changes nothing.
        """
        _, body = http.request("GET", "/v1/recipe-schema")
        return json.loads(body)

    @server.tool(annotations=looks, structured_output=False)
    def inspect_image(
        path: Annotated[str, Field(description="Path of the image file to read")],
        preview: Annotated[
            bool, Field(description="Also return a small preview of the image")
        ] = True,
    ) -> list:
        """Read a local image's format, size, alpha channel and byte count.

        Use it to look at an image before choosing operations, for example to get
        the width and height a crop must fit inside, or to check a file that
        run_task, run_recipe or run_batch saved earlier without running it again.
        Returns JSON with path, format, width, height, has_alpha, frames and
        bytes, then a PNG preview up to 384 pixels unless preview is false or the
        image is too large. Width and height are given after EXIF rotation, as
        the operations see them. It only reads the file and sends nothing to a
        server. It does not read PDFs; run_task and run_recipe render their first
        page.
        """
        name, data = read(path, "path")
        if data.startswith(b"%PDF-"):
            raise ToolError(
                f"{name} is a PDF; run_task and run_recipe render its first page"
            )
        picture = Picture.open(io.BytesIO(data))
        width, height = picture.size
        if picture.getexif().get(274) in (5, 6, 7, 8):
            width, height = height, width
        summary = {
            "path": str(Path(path).expanduser().resolve()),
            "format": (picture.format or "").lower(),
            "width": width,
            "height": height,
            "has_alpha": picture.mode in ("RGBA", "LA", "PA")
            or "transparency" in picture.info,
            "frames": getattr(picture, "n_frames", 1),
            "bytes": len(data),
        }
        if preview and width * height > cfg.MAX_PIXELS:
            summary["note"] = "too large to preview"
            preview = False
        content: list[Any] = [json.dumps(summary)]
        if preview:
            content.append(thumbnail(ImageOps.exif_transpose(picture)))
        return content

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
                "require options; see get_recipe_schema."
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

        Use it for a single step: remove-background, portrait, logo, enhance,
        resize, thumbnail, crop, flip, rotate, adjust, effect, trim, close-mask or
        canvas. For several steps on one image use run_recipe, which decodes the
        image once and encodes it once; for the same steps on many images use
        run_batch. resize, crop, rotate and effect need options; the other tasks
        have defaults. It writes only output_path, and fails without writing if
        that file exists unless overwrite is true. Returns JSON with the saved
        path, format, width, height and bytes, then a PNG preview up to 384
        pixels unless preview is false. In local mode the first AI task
        downloads its model, so that call takes longer.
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
    def run_recipe(
        input_path: InputPath,
        output_path: OutputPath,
        recipe: Annotated[
            Recipe, Field(description="Operations to run in order, and the output")
        ],
        background_path: BackgroundPath = None,
        overwrite: Overwrite = False,
        preview: Preview = True,
    ) -> list:
        """Run a recipe of one or more operations on a local image and save it.

        Use it when one image needs several steps, such as a cutout, then a
        canvas, then a resize: the image is decoded once and encoded once at the
        end. For one named operation run_task is simpler, and for the same recipe
        on many images use run_batch. Call get_recipe_schema for the operations
        and their options. It writes only output_path, and fails without writing
        if that file exists unless overwrite is true. Returns JSON with the saved
        path, format, width, height and bytes, then a PNG preview up to 384
        pixels unless preview is false. In local mode the first AI operation
        downloads its model, so that call takes longer.
        """
        file = destination(output_path, overwrite)
        fields = files(input_path, background_path)
        recipe = recipe.model_copy(update={"output": settle(recipe.output, file)})
        fields["recipe"] = recipe.model_dump_json()
        kind, data = http.request("POST", "/v1/render", fields)
        return deliver(file, kind, data, preview)

    @server.tool(annotations=writes)
    async def run_batch(
        input_paths: Annotated[
            list[str],
            Field(
                min_length=1,
                max_length=MAX_BATCH,
                description="Paths of the source image files",
            ),
        ],
        output_dir: Annotated[
            str, Field(description="Existing folder to save the results in")
        ],
        recipe: Annotated[
            Recipe,
            Field(
                description="Operations to run in order on each image, and the output"
            ),
        ],
        ctx: Context,
        background_path: BackgroundPath = None,
        overwrite: Annotated[
            bool, Field(description="Replace files in output_dir that exist")
        ] = False,
    ) -> dict:
        """Run one recipe on up to 50 local images and save each result in a folder.

        Use it instead of repeated run_recipe calls when many images need the same
        steps, such as a set of product photos or speaker portraits. Each result
        is saved in output_dir under its input's name, as PNG unless the recipe's
        output names png, jpeg, webp or gif (auto also gives PNG). Existing files
        are kept unless overwrite is true, a source file is never replaced, and
        an image that fails does not stop the others. Returns saved and
        failed counts and one entry per input: its saved path, format, width,
        height and bytes, or its error. It returns no previews; use inspect_image
        to look at a result. AI cutouts take seconds per image, so a large batch
        can run for minutes; progress is reported after each image.
        """
        folder = Path(output_dir).expanduser().resolve()
        if not folder.is_dir():
            raise ToolError(f"folder {folder} does not exist")
        fmt = "png" if recipe.output.format == "auto" else recipe.output.format
        suffix = ".jpg" if fmt == "jpeg" else "." + fmt
        names = [Path(path).stem + suffix for path in input_paths]
        seen = set()
        for name in names:
            # Compared without case, as Mac and Windows folders keep one of the two.
            if name.lower() in seen:
                raise ToolError(f"two inputs would be saved as {name}; run them apart")
            seen.add(name.lower())
        output = recipe.output.model_copy(update={"format": fmt})
        body = recipe.model_copy(update={"output": output}).model_dump_json()
        background = background_path and read(background_path, "background_path")

        def one(path, name):
            # The name is derived, so overwrite must never reach the sources.
            target = folder / name
            for source in filter(None, (path, background_path)):
                origin = Path(source).expanduser()
                if target.exists() and origin.exists() and target.samefile(origin):
                    raise ToolError(
                        f"{target} would replace its source; save to another folder"
                    )
            file = destination(target, overwrite)
            fields = {"file": read(path, "input"), "recipe": body}
            if background:
                fields["background"] = background
            kind, data = http.request("POST", "/v1/render", fields)
            return save(file, kind, data)[1]

        results = []
        for done, (path, name) in enumerate(zip(input_paths, names), 1):
            try:
                entry = await asyncio.to_thread(one, path, name)
            except (ToolError, OSError) as e:
                entry = {"error": str(e)}
            results.append({"input": path} | entry)
            await ctx.report_progress(done, len(names), f"{done} of {len(names)}")
        failed = sum("error" in result for result in results)
        return {"saved": len(names) - failed, "failed": failed, "results": results}

    return server


def main(url=None, local=False):
    if local:
        # Agents start this in any folder, so models live in one place per user.
        os.environ.setdefault("PIXMELD_DATA", str(Path.home() / ".pixmeld"))
        build(Local()).run()
        return
    url = url or os.environ.get("PIXMELD_URL", "http://127.0.0.1:8000")
    build(Http(url, os.environ.get("PIXMELD_API_KEY"))).run()
