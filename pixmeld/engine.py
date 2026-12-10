"""Decode trusted formats, apply ordered operations, encode once."""

import io
import math
import time
from functools import lru_cache

import numpy as np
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
from .recipe import (
    Adjust,
    Canvas,
    Crop,
    Cutout,
    Effect,
    Flip,
    Resize,
    Rotate,
    Tint,
    Trim,
)


class BadImage(ValueError):
    pass


class ModelUnavailable(RuntimeError):
    pass


def budget(w, h, frames=1):
    # Peak estimate includes RGBA intermediates, float mask scratch and frame retention.
    if (
        min(w, h) < 1
        or w * h > cfg.MAX_PIXELS
        or w * h * (40 + 8 * frames) > cfg.MAX_MEMORY
    ):
        raise BadImage("image exceeds the pixel or working-memory limit")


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


def native(img):
    return pyvips.Image.new_from_memory(
        img.tobytes(), img.width, img.height, 4, "uchar"
    ).copy(interpretation="srgb")


def resize(img, w, h, fit):
    budget(w, h)
    v = native(img).thumbnail_image(
        w,
        height=h,
        size="force" if fit == "stretch" else "both",
        crop="centre" if fit == "cover" else "none",
    )
    return Image.frombytes("RGBA", (v.width, v.height), v.write_to_memory())


@lru_cache(maxsize=1)
def model():
    if not cfg.model_path().is_file():
        raise ModelUnavailable("provision the model with 'pixmeld model fetch'")
    try:
        import onnxruntime as ort
    except ImportError as e:
        raise ModelUnavailable("install pixmeld[ai] to enable AI cutouts") from e
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = cfg.integer("NATIVE_THREADS", 1)
    opts.inter_op_num_threads = 1
    return ort.InferenceSession(
        str(cfg.model_path()), sess_options=opts, providers=["CPUExecutionProvider"]
    )


def predict_mask(img):
    # U2NETP input and output convention from rembg (see licenses/rembg-MIT.txt).
    rgb = np.asarray(img.convert("RGB").resize((320, 320), Image.Resampling.LANCZOS))
    pixels = rgb / max(int(rgb.max()), 1)
    tensor = (
        ((pixels - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225])
        .transpose(2, 0, 1)[None]
        .astype("float32")
    )
    session = model()
    output = session.run(
        [session.get_outputs()[0].name], {session.get_inputs()[0].name: tensor}
    )[0][0, 0]
    span = float(np.ptp(output))
    values = (output - output.min()) / span if span else np.zeros_like(output)
    return Image.fromarray((values * 255).astype("uint8")).resize(
        img.size, Image.Resampling.LANCZOS
    )


def matte(img, s):
    alpha = img.getchannel("A")
    if s.method == "ai":
        mask = predict_mask(img)
    elif s.method == "chroma" or (s.method == "auto" and alpha.getextrema()[0] == 255):
        # Estimate a flat background from corners. Keep signed channel distances.
        rgb = np.asarray(img)[:, :, :3]
        corners = [rgb[0, 0], rgb[-1, 0], rgb[0, -1], rgb[-1, -1]]
        bg = ImageColor.getrgb(s.color)[:3] if s.color else np.median(corners, axis=0)
        diff = rgb.astype("float32") - np.asarray(bg, dtype="float32")
        d = np.sqrt(np.einsum("ijk,ijk->ij", diff, diff))
        mask = Image.fromarray(
            (np.clip((d - s.tolerance) / s.tolerance, 0, 1) * 255).astype("uint8")
        )
    else:
        mask = Image.new("L", img.size, 255)
    alpha = ImageChops.multiply(alpha, mask)
    if s.feather:
        alpha = alpha.filter(ImageFilter.GaussianBlur(s.feather))
    img.putalpha(alpha)
    return img


def apply(img, s, bg):
    if isinstance(s, Resize):
        return resize(img, s.width, s.height, s.fit)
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
        return img.rotate(s.degrees, Image.Resampling.BICUBIC, expand=True)
    if isinstance(s, Cutout):
        return matte(img, s)
    if isinstance(s, Trim):
        bounds = img.getchannel("A").getbbox()
        if bounds is None:
            raise BadImage("no visible subject")
        budget(
            bounds[2] - bounds[0] + 2 * s.padding, bounds[3] - bounds[1] + 2 * s.padding
        )
        return ImageOps.expand(img.crop(bounds), border=s.padding, fill=(0, 0, 0, 0))
    if isinstance(s, Canvas):
        budget(s.width, s.height)
        if s.background_asset and bg is None:
            raise BadImage("recipe requires a background asset")
        canvas = (
            resize(bg, s.width, s.height, "cover")
            if s.background_asset
            else Image.new("RGBA", (s.width, s.height), s.background)
        )
        subject = resize(img, s.width, max(1, round(s.height * s.scale)), "contain")
        x = (s.width - subject.width) // 2
        if "left" in s.position:
            x = 0
        if "right" in s.position:
            x = s.width - subject.width
        if s.position.endswith("-out"):
            x += round(subject.width * 0.15) * (-1 if "left" in s.position else 1)
        y = (
            s.height - subject.height
            if s.position.startswith("bottom")
            else (s.height - subject.height) // 2
        )
        if s.headroom is not None:
            y = round(s.height * s.headroom)
        if s.shadow:
            shadow = Image.new("RGBA", canvas.size)
            shadow.paste(
                (0, 0, 0, 110),
                (x + 8, y + 12, x + 8 + subject.width, y + 12 + subject.height),
                subject.getchannel("A"),
            )
            canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(10)))
        canvas.alpha_composite(subject, (x, y))
        return canvas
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
        alpha = alpha.point(lambda x: x * s.opacity)
    elif isinstance(s, Effect):
        if s.kind == "blur":
            return (
                img.convert("RGBa")
                .filter(ImageFilter.GaussianBlur(s.radius))
                .convert("RGBA")
            )
        rgb = {
            "invert": ImageOps.invert,
            "grayscale": lambda im: ImageOps.grayscale(im).convert("RGB"),
            "autocontrast": ImageOps.autocontrast,
            "sharpen": lambda im: im.filter(ImageFilter.UnsharpMask(s.radius)),
            "denoise": lambda im: im.filter(ImageFilter.MedianFilter(3)),
        }[s.kind](rgb)
    rgb.putalpha(alpha)
    return rgb


def render(data, recipe, background=None, timings=None):
    try:
        return _render(data, recipe, background, timings if timings is not None else {})
    except (OSError, ValueError, RuntimeError) as e:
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
            budget(step.width, step.height)
            start = time.monotonic()
            v = pyvips.Image.thumbnail_buffer(
                data,
                step.width,
                height=step.height,
                crop="centre" if step.fit == "cover" else "none",
                size="force" if step.fit == "stretch" else "both",
            )
            out = encode_native(v, fmt, recipe.output.quality)
            timings["resize_encode"] = time.monotonic() - start
            return out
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
            for s in steps:
                start = time.monotonic()
                img = apply(img, s, bg)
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
            out = encode_native(native(img), fmt, recipe.output.quality)
        if len(out) > cfg.MAX_OUTPUT:
            raise BadImage("encoded output exceeds configured limit")
        return out


def encode_native(v, fmt, quality):
    if fmt == "jpeg":
        if v.hasalpha():
            v = v.flatten(background=[255, 255, 255])
        data = v.jpegsave_buffer(Q=quality, strip=True)
    elif fmt == "webp":
        data = v.webpsave_buffer(Q=quality, strip=True)
    else:
        data = v.pngsave_buffer(strip=True)
    if len(data) > cfg.MAX_OUTPUT:
        raise BadImage("encoded output exceeds configured limit")
    return data
