"""Connect to `pixmeld mcp` as an MCP client would, list its tools and run one.

    python scripts/platform_smoke.py pixmeld mcp [--local]

Used by the Mac and Windows CI job. With a server, PIXMELD_URL points at
http://127.0.0.1:8000; with --local the tools run in the MCP process.
"""

import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path.cwd()


async def main():
    command, *args = sys.argv[1:]
    server = StdioServerParameters(
        command=command,
        args=args,
        env={**os.environ, "PIXMELD_URL": "http://127.0.0.1:8000"},
    )
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = sorted(t.name for t in (await session.list_tools()).tools)
            print("tools:", tools)
            status = await session.call_tool("server_status", {})
            print("server_status error:", status.is_error, status.content[0].text[:120])
            out = HERE / (
                "mcp-local-mug.png" if "--local" in sys.argv else "mcp-mug.png"
            )
            result = await session.call_tool(
                "run_task",
                {
                    "task": "remove-background",
                    "input_path": str(HERE / "docs/images/examples/product-before.jpg"),
                    "output_path": str(out),
                },
            )
            print(
                "run_task error:",
                result.is_error,
                "| file:",
                out.exists(),
                out.stat().st_size if out.exists() else 0,
            )
            assert not result.is_error and out.exists() and out.stat().st_size > 1000


asyncio.run(main())
