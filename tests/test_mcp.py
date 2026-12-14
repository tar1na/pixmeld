"""The MCP tools run tasks and recipes on local files through the HTTP API."""

import asyncio
import json

from fastapi.testclient import TestClient
from mcp import Client
from PIL import Image

from pixmeld.api import app
from pixmeld.endpoints import TASKS
from pixmeld.mcp_server import Http, ToolError, build


class AppHttp(Http):
    """Send the tools' requests to the app in-process, with an API key."""

    def __init__(self, client):
        self.url, self.client = "http://testserver", client
        self.headers = {"Authorization": "Bearer mcp-test"}

    def request(self, method, path, fields=None):
        files = {k: v for k, v in (fields or {}).items() if isinstance(v, tuple)}
        data = {k: v for k, v in (fields or {}).items() if isinstance(v, str)}
        r = self.client.request(
            method, path, files=files or None, data=data or None, headers=self.headers
        )
        if r.status_code >= 400:
            raise ToolError(f"PixMeld returned {r.status_code}: {r.json()['detail']}")
        return r.headers["content-type"], r.content


def call(server, name, arguments):
    async def go():
        async with Client(server) as client:
            return await client.call_tool(name, arguments)

    return asyncio.run(go())


def tools(server):
    async def go():
        async with Client(server) as client:
            return (await client.list_tools()).tools

    return asyncio.run(go())


def photo(path):
    Image.new("RGB", (40, 20), "teal").save(path)
    return str(path)


def test_tools_write_results_in_the_format_of_the_path(tmp_path, monkeypatch):
    monkeypatch.setenv("PIXMELD_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("PIXMELD_API_KEYS", "mcp-test")
    source = photo(tmp_path / "in.png")
    with TestClient(app) as client:
        server = build(AppHttp(client))
        listed = {tool.name: tool for tool in tools(server)}
        assert set(listed) == {
            "get_status",
            "get_recipe_schema",
            "inspect_image",
            "run_task",
            "run_recipe",
            "run_batch",
        }
        assert all(len(tool.description) > 200 for tool in listed.values())
        tasks = listed["run_task"].input_schema["properties"]["task"]["enum"]
        assert tasks == [task.slug for task in TASKS]

        out = tmp_path / "small.webp"
        result = call(
            server,
            "run_task",
            {
                "task": "resize",
                "input_path": source,
                "output_path": str(out),
                "options": {"width": 10, "height": 10},
            },
        )
        assert not result.is_error, result.content
        summary = json.loads(result.content[0].text)
        assert summary == {
            "path": str(out),
            "format": "webp",
            "width": 10,
            "height": 5,
            "bytes": out.stat().st_size,
        }
        assert Image.open(out).format == "WEBP"
        preview = result.content[1]
        assert preview.type == "image" and preview.mime_type == "image/png"

        out = tmp_path / "tiny.jpg"
        recipe = {"operations": [{"op": "flip", "axis": "horizontal"}]}
        result = call(
            server,
            "run_recipe",
            {
                "input_path": source,
                "output_path": str(out),
                "recipe": recipe,
                "preview": False,
            },
        )
        assert not result.is_error, result.content
        assert len(result.content) == 1
        assert Image.open(out).format == "JPEG"

        ready = call(server, "get_status", {})
        assert json.loads(ready.content[0].text)["ready"] is True
        schema = call(server, "get_recipe_schema", {})
        assert "operations" in json.loads(schema.content[0].text)["properties"]


def test_tools_refuse_unsafe_or_invalid_requests(tmp_path, monkeypatch):
    monkeypatch.setenv("PIXMELD_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("PIXMELD_API_KEYS", "mcp-test")
    source = photo(tmp_path / "in.png")
    existing = tmp_path / "keep.png"
    existing.write_bytes(b"keep")
    with TestClient(app) as client:
        server = build(AppHttp(client))

        def error(name, arguments):
            result = call(server, name, arguments)
            assert result.is_error
            return result.content[0].text

        base = {"task": "thumbnail", "input_path": source}
        assert "exists" in error("run_task", base | {"output_path": str(existing)})
        assert existing.read_bytes() == b"keep"
        assert "not a file" in error(
            "run_task",
            base | {"input_path": str(tmp_path / "nope.png"), "output_path": "x.png"},
        )
        assert "extension" in error(
            "run_task", base | {"output_path": str(tmp_path / "out")}
        )
        # An explicit format does not allow other files, nor writing via a link.
        dotfile = tmp_path / ".profile"
        dotfile.write_text("keep")
        assert "extension" in error(
            "run_task",
            base
            | {
                "output_path": str(dotfile),
                "output": {"format": "png"},
                "overwrite": True,
            },
        )
        assert dotfile.read_text() == "keep"
        link = tmp_path / "link.png"
        link.symlink_to(dotfile)
        assert "symlink" in error(
            "run_task", base | {"output_path": str(link), "overwrite": True}
        )
        assert dotfile.read_text() == "keep"
        # Files that are not images are not sent to the server.
        secret = tmp_path / "id_key"
        secret.write_text("-----BEGIN PRIVATE KEY-----")
        assert "not an image" in error(
            "run_task",
            base | {"input_path": str(secret), "output_path": str(tmp_path / "s.png")},
        )
        assert "does not match" in error(
            "run_recipe",
            {
                "input_path": source,
                "output_path": str(tmp_path / "out.jpg"),
                "recipe": {"operations": [], "output": {"format": "png"}},
            },
        )
        # The server's validation message reaches the agent.
        assert "422" in error(
            "run_task",
            {
                "task": "resize",
                "input_path": source,
                "output_path": str(tmp_path / "r.png"),
            },
        )
        assert not (tmp_path / "r.png").exists()


def test_batch_saves_each_image_and_reports_the_ones_that_fail(tmp_path, monkeypatch):
    from pixmeld.mcp_server import Local

    monkeypatch.setenv("PIXMELD_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("PIXMELD_API_KEYS", "mcp-test")
    first, second = photo(tmp_path / "one.png"), photo(tmp_path / "two.jpg")
    secret = tmp_path / "id_key"
    secret.write_text("-----BEGIN PRIVATE KEY-----")
    recipe = {"operations": [{"op": "resize", "width": 10}]}

    def batch(server, arguments, steps=None):
        async def go():
            async def progress(done, total, message):
                steps.append((done, total))

            async with Client(server) as agent:
                return await agent.call_tool(
                    "run_batch", arguments, progress_callback=steps and progress
                )

        return asyncio.run(go())

    with TestClient(app) as client:
        for name, server in (
            ("http", build(AppHttp(client))),
            ("local", build(Local())),
        ):
            out = tmp_path / name
            out.mkdir()
            (out / "two.png").write_bytes(b"keep")
            arguments = {
                "input_paths": [first, str(secret), second],
                "output_dir": str(out),
                "recipe": recipe,
            }
            steps = [(0, 3)]
            result = batch(server, arguments, steps)
            assert not result.is_error, result.content
            report = json.loads(result.content[0].text)
            assert (report["saved"], report["failed"]) == (1, 2)
            saved, refused, kept = report["results"]
            assert saved == {
                "input": first,
                "path": str(out / "one.png"),
                "format": "png",
                "width": 10,
                "height": 5,
                "bytes": (out / "one.png").stat().st_size,
            }
            assert "not an image" in refused["error"] and "exists" in kept["error"]
            assert (out / "two.png").read_bytes() == b"keep"
            assert steps == [(0, 3), (1, 3), (2, 3), (3, 3)]

            # The recipe's output format names the files; overwrite replaces them.
            arguments["input_paths"] = [second]
            arguments["recipe"] = recipe | {"output": {"format": "jpeg"}}
            assert not batch(server, arguments).is_error
            assert Image.open(out / "two.jpg").format == "JPEG"
            arguments["recipe"] = recipe
            arguments["overwrite"] = True
            report = json.loads(batch(server, arguments).content[0].text)
            assert report["saved"] == 1 and Image.open(out / "two.png").size == (10, 5)

        # Overwrite never reaches a source: the names are derived, not chosen.
        arguments = {"input_paths": [first], "recipe": recipe, "overwrite": True}
        arguments["output_dir"] = str(tmp_path)
        original = (tmp_path / "one.png").read_bytes()
        report = json.loads(batch(server, arguments).content[0].text)
        assert "replace its source" in report["results"][0]["error"]
        assert (tmp_path / "one.png").read_bytes() == original

        # A request refused as a whole writes nothing.
        empty = tmp_path / "empty"
        empty.mkdir()
        base = {"output_dir": str(empty), "recipe": recipe}
        twins = batch(
            server, base | {"input_paths": [first, str(tmp_path / "ONE.jpg")]}
        )
        assert twins.is_error and "saved as" in twins.content[0].text
        assert batch(server, base | {"input_paths": [first] * 51}).is_error
        assert batch(server, base | {"input_paths": []}).is_error
        assert not list(empty.iterdir())
        missing = base | {"input_paths": [first], "output_dir": str(tmp_path / "none")}
        assert "does not exist" in batch(server, missing).content[0].text


def test_inspect_image_describes_a_file_without_a_server(tmp_path):
    server = build(Http("http://127.0.0.1:9"))
    flat = photo(tmp_path / "flat.png")
    result = call(server, "inspect_image", {"path": flat})
    assert not result.is_error, result.content
    assert json.loads(result.content[0].text) == {
        "path": flat,
        "format": "png",
        "width": 40,
        "height": 20,
        "has_alpha": False,
        "frames": 1,
        "bytes": (tmp_path / "flat.png").stat().st_size,
    }
    assert result.content[1].type == "image"

    # A phone photo held upright: its size is reported as the operations see it.
    turned = tmp_path / "turned.jpg"
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (40, 20), "teal").save(turned, exif=exif)
    clear = tmp_path / "clear.png"
    Image.new("RGBA", (8, 8), (0, 0, 0, 0)).save(clear)
    result = call(server, "inspect_image", {"path": str(turned), "preview": False})
    facts = json.loads(result.content[0].text)
    assert (facts["width"], facts["height"]) == (20, 40) and len(result.content) == 1
    result = call(server, "inspect_image", {"path": str(clear)})
    assert json.loads(result.content[0].text)["has_alpha"] is True

    secret = tmp_path / "id_key"
    secret.write_text("-----BEGIN PRIVATE KEY-----")
    document = tmp_path / "page.pdf"
    document.write_bytes(b"%PDF-1.7")
    for path, message in ((secret, "not an image"), (document, "is a PDF")):
        result = call(server, "inspect_image", {"path": str(path)})
        assert result.is_error and message in result.content[0].text


def test_unreachable_server_says_how_to_start_one(tmp_path):
    server = build(Http("http://127.0.0.1:9"))
    result = call(server, "get_status", {})
    assert result.is_error
    assert "pixmeld serve" in result.content[0].text


def test_local_mode_needs_no_server(tmp_path, monkeypatch):
    from pixmeld.mcp_server import Local

    monkeypatch.setenv("PIXMELD_DATA", str(tmp_path / "data"))
    source = photo(tmp_path / "in.png")
    server = build(Local())
    status = json.loads(call(server, "get_status", {}).content[0].text)
    assert status["mode"] == "local" and set(status["models"]) >= {"fast", "portrait"}
    out = tmp_path / "small.webp"
    result = call(
        server,
        "run_task",
        {
            "task": "resize",
            "input_path": source,
            "output_path": str(out),
            "options": {"width": 20},
        },
    )
    assert not result.is_error
    assert Image.open(out).format == "WEBP" and Image.open(out).size == (20, 10)
    recipe = {"operations": [{"op": "resize", "width": 10}]}
    out = tmp_path / "tiny.jpg"
    result = call(
        server,
        "run_recipe",
        {"input_path": source, "output_path": str(out), "recipe": recipe},
    )
    assert not result.is_error and Image.open(out).format == "JPEG"
    # Options are checked as the HTTP API checks them.
    for options in (None, {"width": -1}):
        arguments = {"task": "resize", "input_path": source}
        arguments["output_path"] = str(tmp_path / f"bad-{options is None}.png")
        if options is not None:
            arguments["options"] = options
        assert call(server, "run_task", arguments).is_error


def test_local_mode_downloads_missing_models_once_without_using_stdout(
    monkeypatch, capsys
):
    from pixmeld import cli, model_files
    from pixmeld.mcp_server import Local
    from pixmeld.recipe import Recipe

    have = set()
    monkeypatch.setattr(model_files, "inspect_model", lambda p: {"verified": p in have})

    def fetch(profile):
        print("downloaded", profile)
        have.add(profile)

    monkeypatch.setattr(cli, "fetch_model", fetch)
    portrait = Recipe.model_validate(
        {
            "operations": [
                {"op": "portrait.v1", "cutout": {"method": "ai", "precise": True}}
            ]
        }
    )
    Local.provide(portrait)
    Local.provide(portrait)
    assert have == {"portrait", "precise"}
    out = capsys.readouterr()
    assert out.out == "" and out.err.count("downloaded") == 2
    # Operations without an AI cutout fetch nothing.
    Local.provide(Recipe.model_validate({"operations": [{"op": "flip"}]}))
    assert have == {"portrait", "precise"}


def test_local_and_url_are_exclusive(monkeypatch, capsys):
    import sys

    import pytest

    from pixmeld import cli

    monkeypatch.setattr(sys, "argv", ["pixmeld", "mcp", "--local", "--url", "http://x"])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    assert stop.value.code == 2
    assert "not both" in capsys.readouterr().err
