from PIL import Image, ImageColor, ImageFilter

from .pixels import BadImage, budget, mask_rank, resize


def compose(img, s, bg, source_size):
    w = source_size[0] if s.width == "source" else s.width
    h = source_size[1] if s.height == "source" else s.height
    if w == "aspect":
        w = max(1, round(h * source_size[0] / source_size[1]))
    if h == "aspect":
        h = max(1, round(w * source_size[1] / source_size[0]))
    budget(w, h)
    usable = w - 2 * s.margin, h - 2 * s.margin
    if min(usable) < 1:
        raise BadImage("canvas margin leaves no subject area")
    canvas = Image.new("RGBA", (w, h), s.background)
    if s.background_asset:
        if bg is None:
            raise BadImage("recipe requires a background asset")
        layer = resize(bg, w, h, s.background_fit)
        if s.background_blur:
            layer = (
                layer.convert("RGBa")
                .filter(ImageFilter.GaussianBlur(s.background_blur))
                .convert("RGBA")
            )
        if s.background_tint:
            tint = Image.new("RGBA", layer.size, s.background_tint)
            alpha = layer.getchannel("A")
            layer.alpha_composite(tint)
            layer.putalpha(alpha)
        if s.background_opacity != 1:
            layer.putalpha(
                layer.getchannel("A").point(lambda a: a * s.background_opacity)
            )
        if layer.size == (w, h) and not (
            s.background_opacity != 1
            or s.background_tint
            or s.background_blur
            or s.background_fit != "cover"
        ):
            canvas = layer  # Existing cover recipes retain the asset's alpha.
        else:
            canvas.alpha_composite(
                layer, ((w - layer.width) // 2, (h - layer.height) // 2)
            )
    top = round(h * s.headroom) if s.headroom is not None else None
    target_h = (
        h - (top or 0) - s.margin if s.fill_below_headroom else round(h * s.scale)
    )
    if s.fill_below_headroom and target_h < 1:
        raise BadImage("headroom and margin leave no subject area")
    subject = resize(img, usable[0], max(1, min(usable[1], target_h)), "contain")
    x = (w - subject.width) // 2
    if "left" in s.position:
        x = s.margin
    if "right" in s.position:
        x = w - subject.width - s.margin
    if s.position.endswith("-out"):
        x += round(
            subject.width * (0.15 if s.shoulder_crop is None else s.shoulder_crop)
        ) * (-1 if "left" in s.position else 1)
    y = (
        h - subject.height - s.margin
        if s.position.startswith("bottom")
        else (h - subject.height) // 2
    )
    if top is not None:
        y = max(s.margin, top)
    if s.shadow:
        if s.shadow is True:
            shadow = Image.new("RGBA", (w, h))
            shadow.paste(
                (0, 0, 0, 110),
                (x + 8, y + 12, x + 8 + subject.width, y + 12 + subject.height),
                subject.getchannel("A"),
            )
            canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(10)))
        else:
            spec = s.shadow
            mask = Image.new("L", (w, h))
            mask.paste(subject.getchannel("A"), (x + spec.dx, y + spec.dy))
            if spec.spread:
                mask = mask_rank(mask, spec.spread, True)
            if spec.blur:
                mask = mask.filter(ImageFilter.GaussianBlur(spec.blur))
            shadow = Image.new("RGBA", (w, h), spec.color)
            a = ImageColor.getcolor(spec.color, "RGBA")[3] * spec.opacity / 255
            shadow.putalpha(mask.point(lambda v: v * a))
            canvas.alpha_composite(shadow)
    canvas.alpha_composite(subject, (x, y))
    return canvas
