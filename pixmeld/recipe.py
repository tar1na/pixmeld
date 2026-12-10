"""Public v1 recipe. Preset expansion shares the primitive execution path."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Size = Annotated[int, Field(ge=1, le=8192)]
Unit = Annotated[float, Field(ge=0, le=1)]
Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")]


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Resize(Spec):
    op: Literal["resize"] = "resize"
    width: Size
    height: Size
    fit: Literal["contain", "cover", "stretch"] = "contain"


class Crop(Spec):
    op: Literal["crop"] = "crop"
    x: Annotated[int, Field(ge=0)]
    y: Annotated[int, Field(ge=0)]
    width: Size
    height: Size


class Flip(Spec):
    op: Literal["flip"] = "flip"
    axis: Literal["horizontal", "vertical"] = "horizontal"


class Rotate(Spec):
    op: Literal["rotate"] = "rotate"
    degrees: Annotated[float, Field(ge=-360, le=360)]


class Adjust(Spec):
    op: Literal["adjust"] = "adjust"
    brightness: Annotated[float, Field(ge=0, le=4)] = 1
    contrast: Annotated[float, Field(ge=0, le=4)] = 1
    saturation: Annotated[float, Field(ge=0, le=4)] = 1
    opacity: Unit = 1


class Effect(Spec):
    op: Literal["effect"] = "effect"
    kind: Literal["invert", "grayscale", "blur", "sharpen", "autocontrast", "denoise"]
    radius: Annotated[float, Field(ge=0.1, le=25)] = 2


class Cutout(Spec):
    op: Literal["cutout"] = "cutout"
    method: Literal["auto", "chroma", "ai", "alpha"] = "auto"
    color: Color | None = None
    tolerance: Annotated[int, Field(ge=1, le=220)] = 28
    feather: Annotated[float, Field(ge=0, le=5)] = 0


class Trim(Spec):
    op: Literal["trim"] = "trim"
    padding: Annotated[int, Field(ge=0, le=256)] = 0


class Tint(Spec):
    op: Literal["tint"] = "tint"
    color: Color


class Canvas(Spec):
    op: Literal["canvas"] = "canvas"
    width: Size = 1080
    height: Size = 1080
    background: Color = "#ffffffff"
    background_asset: Literal["background"] | None = None
    position: Literal[
        "left",
        "center",
        "right",
        "bottom-left",
        "bottom-right",
        "left-out",
        "right-out",
    ] = "center"
    scale: Annotated[float, Field(gt=0, le=1)] = 0.85
    headroom: Unit | None = None
    shadow: bool = False


class Portrait(Spec):
    op: Literal["portrait.v1"] = "portrait.v1"
    cutout: Cutout = Field(default_factory=lambda: Cutout(method="ai"))
    layout: Canvas = Field(default_factory=Canvas)
    flip_portrait: bool = False


class Logo(Spec):
    op: Literal["logo.v1"] = "logo.v1"
    cutout: Cutout = Field(default_factory=Cutout)
    padding: Annotated[int, Field(ge=0, le=256)] = 4
    color: Color | None = None


Operation = Annotated[
    Resize
    | Crop
    | Flip
    | Rotate
    | Adjust
    | Effect
    | Cutout
    | Trim
    | Tint
    | Canvas
    | Portrait
    | Logo,
    Field(discriminator="op"),
]


class Output(Spec):
    format: Literal["png", "jpeg", "webp", "gif"] = "png"
    quality: Annotated[int, Field(ge=1, le=100)] = 85


class Recipe(Spec):
    version: Literal[1] = 1
    operations: list[Operation] = Field(default_factory=list, max_length=24)
    output: Output = Field(default_factory=Output)

    def steps(self):
        for step in self.operations:
            if isinstance(step, Portrait):
                yield step.cutout
                yield Trim()
                if step.flip_portrait:
                    yield Flip()
                yield step.layout
            elif isinstance(step, Logo):
                yield step.cutout
                yield Trim(padding=step.padding)
                if step.color:
                    yield Tint(color=step.color)
            else:
                yield step

    @property
    def lane(self):
        return (
            "model"
            if any(isinstance(s, Cutout) and s.method == "ai" for s in self.steps())
            else "image"
        )

    @model_validator(mode="after")
    def bounded(self):
        if len(list(self.steps())) > 32:
            raise ValueError("recipe expands beyond 32 operations")
        return self
