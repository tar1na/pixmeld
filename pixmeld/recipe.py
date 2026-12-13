"""Public v1 recipe. Preset expansion shares the primitive execution path."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Size = Annotated[int, Field(ge=1, le=8192)]
Unit = Annotated[float, Field(ge=0, le=1)]
Region = Literal["all", "largest"]
Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")]


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Resize(Spec):
    op: Literal["resize"] = "resize"
    width: Size | None = None
    height: Size | None = None
    shrink_only: bool = False
    fit: Literal["contain", "cover", "stretch"] = "contain"

    @model_validator(mode="after")
    def check_dimensions(self):
        if self.width is None and self.height is None:
            raise ValueError("resize needs at least one dimension")
        if self.fit != "contain" and (
            None in (self.width, self.height) or self.shrink_only
        ):
            raise ValueError(
                "cover and stretch require both dimensions and allow upscaling"
            )
        return self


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
    expand: bool = True
    degrees: Annotated[float, Field(ge=-360, le=360)]


class Adjust(Spec):
    op: Literal["adjust"] = "adjust"
    lighten: Annotated[float, Field(ge=-1, le=1)] = 0
    brightness: Annotated[float, Field(ge=0, le=4)] = 1
    contrast: Annotated[float, Field(ge=0, le=4)] = 1
    saturation: Annotated[float, Field(ge=0, le=4)] = 1
    opacity: Unit = 1


class Effect(Spec):
    op: Literal["effect"] = "effect"
    kind: Literal[
        "invert",
        "grayscale",
        "blur",
        "sharpen",
        "autocontrast",
        "denoise",
        "edge_outline",
        "local_contrast",
        "edge_preserving_denoise",
    ]
    radius: Annotated[float, Field(ge=0.1, le=25)] = 2


class Cutout(Spec):
    op: Literal["cutout"] = "cutout"
    method: Literal["auto", "chroma", "ai", "alpha", "adaptive"] = "auto"
    color: Color | None = None
    model: Literal["fast", "portrait", "portrait-fast", "quality"] = "fast"
    enhance_contrast: bool = False
    enhance_edges: bool = False
    # AI cutouts: re-estimate alpha along the edge from the photo (closed-form matting).
    refine_edges: bool = True
    # AI cutouts: SAM 2.1 redraws the object inside the model's box (precise model).
    precise: bool = False
    close_radius: Annotated[int, Field(ge=0, le=5)] = 0
    shrink: Annotated[int, Field(ge=0, le=5)] = 0
    black: Unit = 0
    white: Unit = 1
    supersample: Literal[1, 2, 3] = 1
    tolerance: Annotated[int, Field(ge=1, le=220)] = 28
    feather: Annotated[float, Field(ge=0, le=5)] = 0

    @model_validator(mode="after")
    def check_levels(self):
        if self.black >= self.white:
            raise ValueError("black must be below white")
        if self.method not in ("ai", "adaptive") and (
            self.model != "fast"
            or self.enhance_contrast
            or self.enhance_edges
            or self.precise
        ):
            raise ValueError(
                "model, precise and inference preprocessing require ai or adaptive cutout"
            )
        return self


class Pad(Spec):
    op: Literal["pad"] = "pad"
    pixels: Annotated[int, Field(ge=0, le=256)] = 0


class CloseMask(Spec):
    op: Literal["close_mask"] = "close_mask"
    radius: Annotated[int, Field(ge=1, le=5)] = 1


class Trim(Spec):
    region: Region = "all"
    margin: Annotated[int, Field(ge=0, le=256)] = 0
    clean_lower_edge: bool = False
    op: Literal["trim"] = "trim"
    padding: Annotated[int, Field(ge=0, le=256)] = 0


class Tint(Spec):
    op: Literal["tint"] = "tint"
    color: Color


class Shadow(Spec):
    color: Color = "#000000"
    opacity: Unit = 0.43
    dx: Annotated[int, Field(ge=-1024, le=1024)] = 8
    dy: Annotated[int, Field(ge=-1024, le=1024)] = 12
    blur: Annotated[float, Field(ge=0, le=100)] = 10
    spread: Annotated[int, Field(ge=0, le=32)] = 0


class Canvas(Spec):
    op: Literal["canvas"] = "canvas"
    width: Size | Literal["source", "aspect"] = 1080
    height: Size | Literal["source", "aspect"] = 1080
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
    margin: Annotated[int, Field(ge=0, le=1024)] = 0
    fill_below_headroom: bool = False
    shoulder_crop: Unit | None = None
    background_fit: Literal["cover", "contain", "stretch"] = "cover"
    background_opacity: Unit = 1
    background_blur: Annotated[float, Field(ge=0, le=100)] = 0
    background_tint: Color | None = None
    shadow: bool | Shadow = False

    @model_validator(mode="after")
    def check_layout(self):
        if self.width == "aspect" and self.height == "aspect":
            raise ValueError("one canvas dimension must specify a size or source")
        if self.fill_below_headroom and (self.headroom is None or self.headroom == 1):
            raise ValueError("fill_below_headroom needs headroom below one")
        if self.shoulder_crop is not None and not self.position.endswith("-out"):
            raise ValueError("shoulder_crop requires left-out or right-out")
        if not self.background_asset and (
            self.background_tint
            or self.background_opacity != 1
            or self.background_blur
            or self.background_fit != "cover"
        ):
            raise ValueError("background adjustments require background_asset")
        return self


class Portrait(Spec):
    trim_region: Region = "all"
    op: Literal["portrait.v1"] = "portrait.v1"
    cutout: Cutout = Field(
        default_factory=lambda: Cutout(method="ai", model="portrait")
    )
    layout: Canvas = Field(default_factory=Canvas)
    clean_lower_edge: bool = False
    flip_portrait: bool = False

    @model_validator(mode="after")
    def portrait_model(self):
        # People default to the portrait model; the other models stay selectable.
        cut = self.cutout
        if cut.method in ("ai", "adaptive") and "model" not in cut.model_fields_set:
            self.cutout = cut.model_copy(update={"model": "portrait"})
        return self


class Logo(Spec):
    trim_region: Region = "all"
    trim: bool = True
    op: Literal["logo.v1"] = "logo.v1"
    cutout: Cutout = Field(default_factory=Cutout)
    padding: Annotated[int, Field(ge=0, le=256)] = 4
    color: Color | None = None


class BackgroundCutout(Cutout):
    method: Literal["auto", "chroma", "ai", "alpha", "adaptive"] = "ai"
    close_radius: Annotated[int, Field(ge=0, le=5)] = 1


class BackgroundRemoval(Spec):
    op: Literal["remove-background.v1"] = "remove-background.v1"
    cutout: BackgroundCutout = Field(default_factory=BackgroundCutout)
    trim: Trim | None = Field(default_factory=lambda: Trim(region="largest"))


class Enhance(Spec):
    op: Literal["enhance.v1"] = "enhance.v1"
    style: Literal["photo", "detail", "denoise", "outline"] = "photo"

    def steps(self):
        if self.style == "photo":
            yield Adjust(contrast=1.2, saturation=1.1)
            yield Effect(kind="sharpen", radius=0.65)
        elif self.style == "detail":
            yield Effect(kind="local_contrast")
            yield Effect(kind="sharpen", radius=1.25)
            yield Adjust(saturation=1.08)
        else:
            yield Effect(kind="edge_preserving_denoise")
            yield Effect(
                kind="local_contrast" if self.style == "denoise" else "edge_outline"
            )


Operation = Annotated[
    Resize
    | Crop
    | Flip
    | Rotate
    | Adjust
    | Effect
    | Cutout
    | BackgroundRemoval
    | Enhance
    | CloseMask
    | Pad
    | Trim
    | Tint
    | Canvas
    | Portrait
    | Logo,
    Field(
        discriminator="op",
        json_schema_extra={
            "type": "object",
            "properties": {"op": {"type": "string"}},
            "required": ["op"],
        },
    ),
]


class Output(Spec):
    format: Literal["png", "jpeg", "webp", "gif", "auto"] = "png"
    lossless: bool = False
    quality: Annotated[int, Field(ge=1, le=100)] = 85

    @model_validator(mode="after")
    def check_lossless(self):
        if self.lossless and self.format != "webp":
            raise ValueError("lossless selects the WebP lossless encoder")
        return self


class Recipe(Spec):
    version: Literal[1] = 1
    operations: list[Operation] = Field(default_factory=list, max_length=24)
    output: Output = Field(default_factory=Output)

    def steps(self):
        for step in self.operations:
            if isinstance(step, Portrait):
                yield step.cutout
                yield Trim(
                    region=step.trim_region, clean_lower_edge=step.clean_lower_edge
                )
                if step.flip_portrait:
                    yield Flip()
                yield step.layout
            elif isinstance(step, Logo):
                yield step.cutout
                if step.trim:
                    yield Trim(region=step.trim_region, padding=step.padding)
                elif step.padding:
                    yield Pad(pixels=step.padding)
                if step.color:
                    yield Tint(color=step.color)
            elif isinstance(step, BackgroundRemoval):
                yield step.cutout
                if step.trim is not None:
                    yield step.trim
            elif isinstance(step, Enhance):
                yield from step.steps()
            else:
                yield step

    @property
    def lane(self):
        return (
            "model"
            if any(
                isinstance(s, Cutout) and s.method in ("ai", "adaptive")
                for s in self.steps()
            )
            else "image"
        )

    @model_validator(mode="after")
    def bounded(self):
        if len(list(self.steps())) > 32:
            raise ValueError("recipe expands beyond 32 operations")
        return self
