"""Public HTTP types and media types shared by the two submission routes."""

from typing import Literal

from pydantic import Field

from .recipe import Recipe, Spec


class RemoteRequest(Spec):
    source: str = Field(max_length=8192)
    background: str | None = Field(default=None, max_length=8192)
    recipe: Recipe


class JobStatus(Spec):
    id: str
    state: Literal["queued", "running", "succeeded", "failed"]
    status_url: str
    result_url: str | None
    error: str | None


class FieldError(Spec):
    loc: list[str | int]
    msg: str


class ErrorResponse(Spec):
    detail: str | list[FieldError]


def errors(*codes):
    descriptions = {
        400: "Malformed multipart data",
        401: "Bearer key required",
        404: "Unknown or expired job",
        408: "Client disconnected",
        409: "Conflicting request or pending result",
        413: "Asset exceeds byte limit",
        415: "Unsupported content type",
        422: "Invalid recipe or image",
        429: "Queue or storage is full",
        503: "Model unavailable or deadline exceeded",
        500: "Processing failed",
    }
    result = {
        i: {"model": ErrorResponse, "description": descriptions[i]} for i in codes
    }
    for i in (409, 429, 503):
        if i in result:
            result[i]["headers"] = {
                "Retry-After": {
                    "description": "Delay in seconds when retrying is appropriate",
                    "schema": {"type": "integer"},
                }
            }
    return result


BINARY = {
    "description": "Encoded image",
    "content": {
        f"image/{fmt}": {"schema": {"type": "string", "format": "binary"}}
        for fmt in ("png", "jpeg", "webp", "gif")
    },
}
BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file", "recipe"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "background": {"type": "string", "format": "binary"},
                        "recipe": {
                            "type": "string",
                            "contentMediaType": "application/json",
                            "contentSchema": {"$ref": "#/components/schemas/Recipe"},
                            "description": "JSON-encoded Recipe",
                        },
                    },
                }
            },
            "application/json": {
                "schema": {"$ref": "#/components/schemas/RemoteRequest"}
            },
        },
    }
}


def install_contract(app, remote_tasks=()):
    generate = app.openapi

    def openapi():
        if app.openapi_schema is None:
            document = generate()
            components = document["components"]["schemas"]
            for model in (RemoteRequest, *remote_tasks):
                schema = model.model_json_schema(
                    ref_template="#/components/schemas/{model}"
                )
                components.update(schema.pop("$defs", {}))
                components[model.__name__] = schema
            # A bearer token is optional on an unconfigured loopback deployment.
            for path in document["paths"].values():
                for operation in path.values():
                    if (
                        isinstance(operation, dict)
                        and operation.get("security")
                        and {} not in operation["security"]
                    ):
                        operation["security"].append({})
        return app.openapi_schema

    app.openapi = openapi
