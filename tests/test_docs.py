"""Keep published recipes, endpoint examples and JSON snippets in step with the schema."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

from pixmeld.endpoints import TASKS
from pixmeld.recipe import Recipe

ROOT = Path(__file__).resolve().parents[1]
TASK_MAP = {task.slug: task for task in TASKS}
ENDPOINT_DOC = (ROOT / "docs/image-endpoints.md").read_text()
ROWS = re.findall(r"^\| ([a-z-]+) \| `(\{.*?\})` \|", ENDPOINT_DOC, re.M)


@pytest.mark.parametrize("path", sorted((ROOT / "examples").glob("*.json")), ids=str)
def test_example_recipes_validate(path):
    Recipe.model_validate_json(path.read_text())


def test_every_named_endpoint_is_documented():
    assert sorted(slug for slug, _ in ROWS) == sorted(TASK_MAP)


@pytest.mark.parametrize("slug,options", ROWS)
def test_endpoint_option_examples_validate(slug, options):
    TASK_MAP[slug].options.model_validate_json(options)


@pytest.mark.parametrize(
    "doc", ["README.md", "docs/usage.md", "docs/image-endpoints.md"]
)
def test_json_snippets_validate(doc):
    blocks = re.findall(r"```json\n(.*?)```", (ROOT / doc).read_text(), re.S)
    assert blocks
    for block in map(json.loads, blocks):
        if "source" in block:
            TASK_MAP["remove-background"].remote.model_validate(block)
        else:
            Recipe.model_validate(block)


def test_api_reference_is_current():
    spec = importlib.util.spec_from_file_location(
        "api_docs", ROOT / "scripts/api_docs.py"
    )
    api_docs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api_docs)
    for path, text in api_docs.generated().items():
        assert path.read_text() == text, (
            f"run python scripts/api_docs.py to update {path.name}"
        )


def test_operation_explorer_is_current():
    if not (ROOT / "docs/explorer").exists():
        pytest.skip("the source distribution leaves out the explorer")
    spec = importlib.util.spec_from_file_location(
        "explorer", ROOT / "scripts/explorer.py"
    )
    explorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(explorer)
    assert (ROOT / "docs/explorer/catalog.js").read_text() == explorer.generated(), (
        "run python scripts/explorer.py to update docs/explorer/catalog.js"
    )
    for entry in explorer.ENTRIES:
        for side in ("before", "after"):
            assert (ROOT / f"docs/explorer/img/{entry['id']}-{side}.webp").exists(), (
                "run python scripts/explorer.py --images"
            )


@pytest.mark.parametrize(
    "doc", ["README.md", "docs/usage.md", "docs/image-endpoints.md", "docs/api.md"]
)
def test_curl_examples_send_valid_json(doc):
    blocks = re.findall(r"```sh\n(.*?)```", (ROOT / doc).read_text(), re.S)
    commands = [c for block in blocks for c in block.split("curl ")[1:]]
    checked = 0
    for command in commands:
        endpoint = re.search(r"localhost:8000(/v1/\S+)", command)
        # values starting with < are curl file references, checked as examples above
        for field, value in re.findall(r"-F '(options|recipe)=([^'<][^']*)'", command):
            if field == "recipe":
                Recipe.model_validate_json(value)
            else:
                slug = endpoint.group(1).removeprefix("/v1/images/")
                TASK_MAP[slug].options.model_validate_json(value)
            checked += 1
    assert checked or doc != "README.md"


def test_mcp_registry_entry_matches_the_package():
    import tomllib

    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    server = json.loads((ROOT / "server.json").read_text())
    assert server["version"] == version
    assert [p["version"] for p in server["packages"]] == [version]
    assert len(server["description"]) <= 100
    # The registry checks that the PyPI README names the server.
    assert f"<!-- mcp-name: {server['name']} -->" in (ROOT / "README.md").read_text()


def test_claude_plugin_runs_the_current_release():
    import tomllib

    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    plugin = json.loads((ROOT / "plugin/.claude-plugin/plugin.json").read_text())
    server = json.loads((ROOT / "plugin/.mcp.json").read_text())["mcpServers"][
        "pixmeld"
    ]
    assert plugin["version"] == version
    assert server["command"] == "uvx"
    assert server["args"] == [f"pixmeld=={version}", "mcp", "--local"]
