"""Named tasks are typed shortcuts to one public recipe operation or preset."""

from dataclasses import dataclass
from typing import Literal

from pydantic import Field, create_model

from .recipe import (
    Adjust,
    BackgroundRemoval,
    Canvas,
    CloseMask,
    Crop,
    Effect,
    Enhance,
    Flip,
    Logo,
    Output,
    Portrait,
    Resize,
    Rotate,
    Size,
    Spec,
    Trim,
)


class Thumbnail(Resize):
    width: Size = 150
    height: Size = 150
    fit: Literal["contain"] = "contain"
    shrink_only: Literal[True] = True


class RemoteAsset(Spec):
    source: str = Field(max_length=8192)
    background: str | None = Field(default=None, max_length=8192)


@dataclass(frozen=True)
class Task:
    slug: str
    options: type[Spec]
    remote: type[RemoteAsset]
    required: bool

    def request_body(self):
        def ref(model):
            return {"$ref": "#/components/schemas/" + model.__name__}

        def encoded(model):
            return {
                "type": "string",
                "contentMediaType": "application/json",
                "contentSchema": ref(model),
                "description": f"JSON-encoded {model.__name__}",
            }

        return {
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {"schema": ref(self.remote)},
                    "multipart/form-data": {
                        "schema": {
                            "type": "object",
                            "required": ["file", "options"]
                            if self.required
                            else ["file"],
                            "properties": {
                                "file": {"type": "string", "format": "binary"},
                                "background": {"type": "string", "format": "binary"},
                                "options": encoded(self.options),
                                "output": encoded(Output),
                            },
                        }
                    },
                },
            }
        }


def task(slug, options, required=False):
    default = ... if required else Field(default_factory=options)
    remote = create_model(
        "Remote" + options.__name__,
        __base__=RemoteAsset,
        options=(options, default),
        output=(Output, Field(default_factory=Output)),
    )
    return Task(slug, options, remote, required)


TASKS = (
    task("resize", Resize, True),
    task("thumbnail", Thumbnail),
    task("crop", Crop, True),
    task("flip", Flip),
    task("rotate", Rotate, True),
    task("adjust", Adjust),
    task("effect", Effect, True),
    task("enhance", Enhance),
    task("remove-background", BackgroundRemoval),
    task("trim", Trim),
    task("close-mask", CloseMask),
    task("canvas", Canvas),
    task("logo", Logo),
    task("portrait", Portrait),
)
