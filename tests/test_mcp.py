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
        assert set(listed) == {"server_status", "recipe_schema", "run_task", "render"}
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

        out = tmp_path / "flipped.jpg"
        recipe = {"operations": [{"op": "flip", "axis": "horizontal"}]}
        result = call(
            server,
            "render",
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

        ready = call(server, "server_status", {})
        assert json.loads(ready.content[0].text)["ready"] is True
        schema = call(server, "recipe_schema", {})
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
            "render",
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


def test_unreachable_server_says_how_to_start_one(tmp_path):
    server = build(Http("http://127.0.0.1:9"))
    result = call(server, "server_status", {})
    assert result.is_error
    assert "pixmeld serve" in result.content[0].text
