"""Write the HTTP API reference from the app's OpenAPI schema.

python scripts/api_docs.py          # writes docs/api.md and docs/openapi.json
python scripts/api_docs.py --check  # fails if either file is out of date
"""

import json
import sys
from pathlib import Path

from pixmeld.api import app

ROOT = Path(__file__).resolve().parents[1]
MARKDOWN, SPEC = ROOT / "docs/api.md", ROOT / "docs/openapi.json"

INTRO = """\
# HTTP API reference

This reference is generated from the OpenAPI schema of PixMeld {version} by `scripts/api_docs.py`. The same schema is in [openapi.json](openapi.json): import it into an API client such as Postman or Insomnia, or generate a typed client from it. A running server also serves it at `/openapi.json`, with interactive docs at `/docs`.

Examples in this reference use `http://localhost:8000`, the address of the local Compose install.

## Authentication

Without configured keys, every caller shares one identity. When `PIXMELD_API_KEYS` or `PIXMELD_API_KEYS_FILE` sets keys, send `Authorization: Bearer <key>` on every processing, job and metrics request. Each key owns its jobs: another key gets 404 for them. `/health`, `/ready`, `/source`, `/v1/recipe-schema`, `/docs` and `/openapi.json` never need a key.

## Sending an image

Endpoints that process an image accept two request formats:

- **Upload** (`multipart/form-data`): the image in the `file` field, plus JSON text fields. `/v1/render` and `/v1/jobs` take a `recipe`; the [image task endpoints](#image-tasks) take `options` and `output`. An optional `background` file is an image a canvas can place behind the subject with `"background_asset":"background"`.
- **Remote source** (`application/json`): only when the server sets `PIXMELD_REMOTE=1`. The body names a public HTTPS `source` URL, and optionally a `background` URL, instead of uploading files. See [RemoteRequest](#remoterequest).

```sh
curl --fail-with-body -sS http://localhost:8000/v1/render \\
  -F file=@photo.jpg -F 'recipe={{"version":1,"operations":[{{"op":"resize","width":640}}],"output":{{"format":"webp"}}}}' \\
  -o photo.webp
```

A successful render returns the encoded image with the matching `Content-Type` (`image/png`, `image/jpeg`, `image/webp` or `image/gif`).

## Errors

Errors return JSON in the [ErrorResponse](#errorresponse) shape. `detail` is a message, or for an invalid request a list of [FieldError](#fielderror) objects that point at the offending field:

```json
{{"detail":[{{"loc":["operations",0,"resize","width"],"msg":"Input should be less than or equal to 8192"}}]}}
```

| Status | Meaning |
|---|---|
{errors}

When a 409, 429 or 503 response carries `Retry-After`, wait that many seconds before retrying.
"""


def anchor(name):
    return f"[{name}](#{name.lower()})"


def ref_name(schema):
    return schema["$ref"].rsplit("/", 1)[-1]


def type_of(s):
    if "$ref" in s:
        return anchor(ref_name(s))
    if "anyOf" in s or "oneOf" in s:
        options = [o for o in s.get("anyOf", s.get("oneOf")) if o.get("type") != "null"]
        text = " or ".join(type_of(o) for o in options)
        return text + (
            " or null" if len(options) < len(s.get("anyOf", s.get("oneOf", []))) else ""
        )
    if "const" in s:
        return f"`{json.dumps(s['const'])}`"
    if "enum" in s:
        return " \\| ".join(f"`{json.dumps(v)}`" for v in s["enum"])
    kind = s.get("type", "any")
    if kind == "array":
        if "prefixItems" in s:
            return "[" + ", ".join(type_of(i) for i in s["prefixItems"]) + "]"
        return f"array of {type_of(s.get('items', {}))}"
    if s.get("format") == "binary":
        return "file"
    return kind


def bounds(s):
    parts = []
    for branch in s.get("anyOf", [s]):
        for key, sign in (
            ("minimum", "≥"),
            ("exclusiveMinimum", ">"),
            ("maximum", "≤"),
            ("exclusiveMaximum", "<"),
        ):
            if key in branch:
                parts.append(f"{sign} {branch[key]}")
        if "maxLength" in branch:
            parts.append(f"at most {branch['maxLength']} characters")
        if "pattern" in branch:
            parts.append(f"matches `{branch['pattern']}`")
        if "minItems" in branch or "maxItems" in branch:
            parts.append(
                f"{branch.get('minItems', 0)}–{branch.get('maxItems', '∞')} items"
            )
    return ", ".join(parts)


def default_of(name, s, required):
    if name in required:
        return "required"
    if "default" in s:
        return f"`{json.dumps(s['default'])}`"
    return "optional"


def schema_section(name, s):
    lines = [f"### {name}", ""]
    if s.get("description"):
        lines += [s["description"], ""]
    props = s.get("properties", {})
    if not props:
        return lines + [f"Type: {type_of(s)}", ""]
    required = set(s.get("required", []))
    lines += ["| Field | Type | Default | Limits |", "|---|---|---|---|"]
    for field, fs in props.items():
        lines.append(
            f"| `{field}` | {type_of(fs)} | {default_of(field, fs, required)} | {bounds(fs)} |"
        )
    return lines + [""]


def body_fields(op):
    """Describe a request body's formats, in the order the operation lists them."""
    out = []
    for media, content in op.get("requestBody", {}).get("content", {}).items():
        schema = content["schema"]
        if media == "application/json":
            out.append(f"- `application/json` (remote source): {type_of(schema)}")
            continue
        required = set(schema.get("required", []))
        fields = []
        for field, fs in schema["properties"].items():
            kind = (
                type_of(fs["contentSchema"]) + " as JSON text"
                if "contentSchema" in fs
                else type_of(fs)
            )
            fields.append(
                f"`{field}` ({kind}{', required' if field in required else ''})"
            )
        out.append(f"- `{media}`: " + ", ".join(fields))
    return out


def responses(op):
    rows = []
    for code, r in op["responses"].items():
        content = r.get("content", {})
        if (
            "application/json" in content
            and "$ref" in content["application/json"]["schema"]
        ):
            body = anchor(ref_name(content["application/json"]["schema"]))
        elif any(m.startswith("image/") for m in content):
            body = "image"
        else:
            body = "JSON"
        headers = ", ".join(f"`{h}`" for h in r.get("headers", {}))
        rows.append(f"| {code} | {r['description']} | {body} | {headers} |")
    return ["| Status | Meaning | Body | Headers |", "|---|---|---|---|", *rows]


SERVICE_NOTES = {
    "/health": 'Liveness: `{"status":"alive"}` while the process runs.',
    "/ready": "Readiness: 200 when the job store and every worker are healthy, otherwise 503. Reports which background-removal models are installed and verified.",
    "/metrics": "Job counts by state, render totals and worker memory.",
    "/v1/recipe-schema": "The JSON Schema of [Recipe](#recipe), with every operation, enum, limit and default.",
    "/source": "Where to download the corresponding source of the running build, as the AGPL requires.",
    "/v1/render": "Run a [Recipe](#recipe) and return the image in the response.",
    "/v1/jobs": "Queue a [Recipe](#recipe) and return 202 with a [JobStatus](#jobstatus) and a `Location` header. Send `Idempotency-Key` to make retries safe: the same key with the same content returns the original job, and with different content returns 409.",
    "/v1/jobs/{key}": "The job's [JobStatus](#jobstatus): `queued`, `running`, `succeeded` or `failed`.",
    "/v1/jobs/{key}/result": "The finished image. Returns 409 with `Retry-After` while the job is pending, the job's own error status (422, 500 or 503) if it failed, and 404 once the result expires (24 hours by default).",
}


def operation_section(method, path, op):
    lines = [f"### `{method.upper()} {path}`", ""]
    if path in SERVICE_NOTES:
        lines += [SERVICE_NOTES[path], ""]
    lines.append(
        "Needs a key when keys are configured."
        if op.get("security")
        else "No key needed."
    )
    lines.append("")
    for p in op.get("parameters", []):
        where = "header" if p["in"] == "header" else f"{p['in']} parameter"
        lines.append(
            f"- `{p['name']}` ({where}{', required' if p.get('required') else ''})"
        )
    lines += body_fields(op)
    if op.get("parameters") or op.get("requestBody"):
        lines.append("")
    return lines + responses(op) + [""]


def markdown(spec):
    paths, schemas = spec["paths"], spec["components"]["schemas"]
    codes = {}
    for ops in paths.values():
        for op in ops.values():
            for code, r in op["responses"].items():
                if code >= "400":
                    codes.setdefault(code, r["description"])
    errors = "\n".join(f"| {c} | {d} |" for c, d in sorted(codes.items()))
    out = [INTRO.format(version=spec["info"]["version"], errors=errors)]

    tasks = [
        (p, o["post"])
        for p, o in paths.items()
        if "Image tasks" in o.get("post", {}).get("tags", [])
    ]
    other = [
        (p, m, op)
        for p, ops in paths.items()
        for m, op in ops.items()
        if (p, op) not in tasks
    ]
    service = [
        x for x in other if not x[1] == "post" and not x[0].startswith("/v1/jobs")
    ]
    processing = [x for x in other if x not in service]

    out += ["## Service endpoints", ""]
    for path, method, op in service:
        out += operation_section(method, path, op)
    out += ["## Rendering and jobs", ""]
    for path, method, op in processing:
        out += operation_section(method, path, op)

    out += [
        "## Image tasks",
        "",
        "`POST /v1/images/{task}` runs one operation without writing a recipe. Upload the image as `file` with optional JSON text fields `options` (the task's options) and `output` (an [Output](#output)), or send the remote-source JSON. Responses are the same as for [`POST /v1/render`](#post-v1render). The [image endpoints guide](image-endpoints.md) has an options example for every task.",
        "",
        "| Endpoint | Options | Remote-source body |",
        "|---|---|---|",
    ]
    for path, op in tasks:
        form = op["requestBody"]["content"]["multipart/form-data"]["schema"][
            "properties"
        ]
        remote = op["requestBody"]["content"]["application/json"]["schema"]
        out.append(
            f"| `POST {path}` | {type_of(form['options']['contentSchema'])} | {type_of(remote)} |"
        )
    out += [
        "",
        "## Schemas",
        "",
        "Fields marked required must be sent; every other field may be left out to use its default.",
        "",
    ]
    for name, s in schemas.items():
        out += schema_section(name, s)
    return "\n".join(out).rstrip() + "\n"


def generated():
    spec = app.openapi()
    return {
        MARKDOWN: markdown(spec),
        SPEC: json.dumps(spec, indent=2, ensure_ascii=False) + "\n",
    }


if __name__ == "__main__":
    stale = [
        p for p, text in generated().items() if not p.exists() or p.read_text() != text
    ]
    if "--check" in sys.argv:
        for p in stale:
            print(
                f"{p.relative_to(ROOT)} is out of date: run python scripts/api_docs.py"
            )
        sys.exit(1 if stale else 0)
    for p, text in generated().items():
        p.write_text(text)
