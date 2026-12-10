"""Decode trusted formats, apply ordered operations, encode once."""

import io
import math
import time
from dataclasses import dataclass

import pyvips
from PIL import (
    Image,
    ImageChops,
    ImageCms,
    ImageColor,
    ImageEnhance,
    ImageFilter,
    ImageOps,
    UnidentifiedImageError,
)

from . import config as cfg
from .encoding import encode_native
from .layout import compose
from .masks import clean_bounds, close_mask, matte
from .pixels import BadImage, ModelUnavailable, budget, native, resize
from .recipe import (
    Adjust,
    Canvas,
    CloseMask,
    Crop,
    Cutout,
    Effect,
    Flip,
    Pad,
    Resize,
    Rotate,
    Tint,
    Trim,
)


def decode(data):
    if data.startswith(b"%PDF"):
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass or not len(doc):
                raise BadImage("PDF must contain an accessible first page")
            page = doc[0]
            box = (page.rect * pymupdf.Matrix(2, 2)).irect
            budget(box.width, box.height)
            pix = page.get_pixmap(
                matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csRGB, alpha=False
            )
            return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    try:
        img = Image.open(
            io.BytesIO(data), formats=["JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF"]
        )
    except (UnidentifiedImageError, Image.DecompressionBombError) as e:
        raise BadImage("unsupported or oversized image") from e
    budget(*img.size)
    return img


def normalize(img):
    frame = ImageOps.exif_transpose(img)
    profile = frame.info.get("icc_profile")
    rgba = frame.convert("RGBA")
    if profile:
        src = ImageCms.ImageCmsProfile(io.BytesIO(profile))
        color = (
            frame if frame.mode in ("CMYK", "RGB", "L", "LAB") else rgba.convert("RGB")
        )
        rgb = ImageCms.profileToProfile(
            color, src, ImageCms.createProfile("sRGB"), outputMode="RGB"
        )
        rgb.putalpha(rgba.getchannel("A"))
        rgba = rgb
    rgba.info.clear()
    return rgba


def apply(img, s, bg, source_size):
    if isinstance(s, Resize):
        w, h = resize_box(s, img.size)
        return resize(img, w, h, s.fit)
    if isinstance(s, Crop):
        if s.x + s.width > img.width or s.y + s.height > img.height:
            raise BadImage("crop exceeds image bounds")
        return img.crop((s.x, s.y, s.x + s.width, s.y + s.height))
    if isinstance(s, Flip):
        return ImageOps.mirror(img) if s.axis == "horizontal" else ImageOps.flip(img)
    if isinstance(s, Rotate):
        rad = math.radians(s.degrees)
        budget(
            math.ceil(abs(img.width * math.cos(rad)) + abs(img.height * math.sin(rad)))
            + 2,
            math.ceil(abs(img.width * math.sin(rad)) + abs(img.height * math.cos(rad)))
            + 2,
        )
        return img.rotate(s.degrees, Image.Resampling.BICUBIC, expand=s.expand)
    if isinstance(s, Cutout):
        return matte(img, s)
    if isinstance(s, CloseMask):
        img.putalpha(close_mask(img.getchannel("A"), s.radius))
        return img
    if isinstance(s, Trim):
        bounds = clean_bounds(img.getchannel("A"), s.clean_lower_edge, s.region)
        if bounds is None and s.region == "largest":
            bounds = (0, 0, img.width, img.height)
        if bounds is None:
            raise BadImage("no visible subject")
        if s.margin:
            x, y, right, bottom = bounds
            bounds = (
                max(0, x - s.margin),
                max(0, y - s.margin),
                min(img.width, right + s.margin),
                min(img.height, bottom + s.margin),
            )
        budget(
            bounds[2] - bounds[0] + 2 * s.padding, bounds[3] - bounds[1] + 2 * s.padding
        )
        return ImageOps.expand(img.crop(bounds), border=s.padding, fill=(0, 0, 0, 0))
    if isinstance(s, Canvas):
        return compose(img, s, bg, source_size)
    if isinstance(s, Pad):
        budget(img.width + 2 * s.pixels, img.height + 2 * s.pixels)
        return ImageOps.expand(img, border=s.pixels, fill=(0, 0, 0, 0))
    alpha = img.getchannel("A")
    rgb = img.convert("RGB")
    if isinstance(s, Tint):
        rgb = Image.new("RGB", img.size, ImageColor.getrgb(s.color)[:3])
        alpha = alpha.point(lambda x: x * ImageColor.getcolor(s.color, "RGBA")[3] / 255)
    elif isinstance(s, Adjust):
        for enhancer, value in (
            (ImageEnhance.Brightness, s.brightness),
            (ImageEnhance.Contrast, s.contrast),
            (ImageEnhance.Color, s.saturation),
        ):
            if value != 1:
                rgb = enhancer(rgb).enhance(value)
        if s.lighten:
            rgb = rgb.point(lambda x: round(x + 255 * s.lighten))
        alpha = alpha.point(lambda x: x * s.opacity)
    elif isinstance(s, Effect):
        if s.kind == "blur":
            return (
                img.convert("RGBa")
                .filter(ImageFilter.GaussianBlur(s.radius))
                .convert("RGBA")
            )
        if s.kind == "local_contrast":
            # Equalize perceptual lightness without equalizing hue channels separately.
            v = native(img).extract_band(0, n=3).colourspace("lab")
            lightness = (
                v[0]
                .linear(2.55, 0)
                .cast("uchar")
                .hist_local(min(31, img.width), min(31, img.height), max_slope=2)
                .linear(1 / 2.55, 0)
            )
            enhanced = (
                lightness.bandjoin([v[1], v[2]])
                .copy(interpretation="lab")
                .colourspace("srgb")
                .cast("uchar")
            )
            rgb = Image.blend(
                rgb, Image.frombytes("RGB", img.size, enhanced.write_to_memory()), 0.4
            )
            rgb.putalpha(alpha)
            return rgb
        if s.kind == "edge_preserving_denoise":
            smooth = rgb.filter(ImageFilter.MedianFilter(3))
            delta = (
                ImageChops.difference(rgb, smooth)
                .convert("L")
                .point(lambda x: min(255, 8 * x))
            )
            rgb = Image.composite(rgb, smooth, delta)
            rgb.putalpha(alpha)
            return rgb
        rgb = {
            "invert": ImageOps.invert,
            "grayscale": lambda im: ImageOps.grayscale(im).convert("RGB"),
            "autocontrast": ImageOps.autocontrast,
            "sharpen": lambda im: im.filter(ImageFilter.UnsharpMask(s.radius)),
            "denoise": lambda im: im.filter(ImageFilter.MedianFilter(3)),
            "edge_outline": lambda im: ImageOps.autocontrast(
                im.filter(ImageFilter.FIND_EDGES)
            ),
        }[s.kind](rgb)
    else:
        raise TypeError(f"unhandled recipe operation {type(s).__name__}")
    rgb.putalpha(alpha)
    return rgb


def resize_box(step, size):
    sw, sh = size
    w = step.width or max(1, round(step.height * sw / sh))
    h = step.height or max(1, round(step.width * sh / sw))
    if step.shrink_only:
        w, h = min(w, sw), min(h, sh)
    budget(w, h)
    return w, h


@dataclass(frozen=True)
class Rendered:
    data: bytes
    format: str


def render(data, recipe, background=None, timings=None):
    return render_result(data, recipe, background, timings).data


def render_result(data, recipe, background=None, timings=None):
    try:
        return _render(data, recipe, background, timings if timings is not None else {})
    except (OSError, ValueError, RuntimeError, pyvips.Error) as e:
        if isinstance(e, (BadImage, ModelUnavailable)):
            raise
        raise BadImage("image could not be decoded or transformed") from e


def _render(data, recipe, background, timings):
    bg = None
    if background:
        with decode(background) as b:
            bg = normalize(b)
    fmt = recipe.output.format
    with decode(data) as src:
        steps = list(recipe.steps())
        if (
            src.format == "JPEG"
            and src.mode == "RGB"
            and not src.info.get("icc_profile")
            and len(steps) == 1
            and isinstance(steps[0], Resize)
            and fmt in ("png", "jpeg", "webp")
        ):
            step = steps[0]
            oriented_size = (
                src.size[::-1] if src.getexif().get(274) in (5, 6, 7, 8) else src.size
            )
            w, h = resize_box(step, oriented_size)
            start = time.monotonic()
            v = pyvips.Image.thumbnail_buffer(
                data,
                w,
                height=h,
                crop="centre" if step.fit == "cover" else "none",
                size="force" if step.fit == "stretch" else "both",
            )
            out = encode_native(v, fmt, recipe.output.quality, recipe.output.lossless)
            timings["resize_encode"] = time.monotonic() - start
            return Rendered(out, fmt)
        frames = []
        durations = []
        loop = src.info.get("loop")
        for index in range(cfg.MAX_FRAMES + 1):
            try:
                src.seek(index)
            except EOFError:
                break
            if index == cfg.MAX_FRAMES:
                raise BadImage("too many animation frames")
            budget(*src.size, index + 1)
            img = normalize(src)
            source_size = img.size
            for s in steps:
                start = time.monotonic()
                img = apply(img, s, bg, source_size)
                timings[s.op] = timings.get(s.op, 0) + time.monotonic() - start
                budget(*img.size, index + 1)
            if fmt != "gif":
                break
            frames.append(img)
            durations.append(src.info.get("duration", 100))
        if fmt == "gif":
            dest = io.BytesIO()
            args = {} if loop is None else {"loop": loop}
            frames[0].save(
                dest,
                "GIF",
                save_all=True,
                append_images=frames[1:],
                duration=durations,
                disposal=2,
                **args,
            )
            out = dest.getvalue()
        else:
            if fmt == "auto":
                fmt = "jpeg" if img.getchannel("A").getextrema()[0] == 255 else "png"
            out = encode_native(
                native(img), fmt, recipe.output.quality, recipe.output.lossless
            )
        if len(out) > cfg.MAX_OUTPUT:
            raise BadImage("encoded output exceeds configured limit")
        return Rendered(out, fmt)
