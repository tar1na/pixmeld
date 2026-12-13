import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageFilter, ImageOps

from . import config as cfg
from .model_files import inspect_model
from .pixels import ModelUnavailable, budget

_session = None
_profile = None


def model(profile):
    global _session, _profile
    state = inspect_model(profile)
    if not state["verified"]:
        _session = None
        _profile = None
        raise ModelUnavailable(
            f"{profile} model: {state['problem']}; run '{state['repair']}'"
        )
    if _session is not None and _profile == profile:
        return _session
    try:
        import onnxruntime as ort
    except ImportError as e:
        raise ModelUnavailable("install pixmeld[ai] to enable AI cutouts") from e
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = cfg.integer("NATIVE_THREADS", 1)
    opts.inter_op_num_threads = 1
    _session = None
    _profile = profile
    _session = ort.InferenceSession(
        str(cfg.model_path(profile)),
        sess_options=opts,
        providers=["CPUExecutionProvider"],
    )
    return _session


# MODNet's input: the long side at this size, both sides multiples of 32.
PORTRAIT_SIDE = 768


def _modnet(img, session):
    w, h = img.size
    scale = PORTRAIT_SIDE / max(w, h)
    size = tuple(max(32, round(side * scale / 32) * 32) for side in (w, h))
    rgb = np.asarray(
        img.convert("RGB").resize(size, Image.Resampling.BILINEAR), dtype="float32"
    )
    tensor = (rgb / 127.5 - 1).transpose(2, 0, 1)[None]
    output = session.run(
        [session.get_outputs()[0].name], {session.get_inputs()[0].name: tensor}
    )[0][0, 0]
    return np.clip(output, 0, 1)


def _ormbg(img, session):
    # As ormbg's utils/inference.py: 1024 x 1024 bilinear, pixels in 0..1, min-max.
    rgb = np.asarray(
        img.convert("RGB").resize((1024, 1024), Image.Resampling.BILINEAR),
        dtype="float32",
    )
    output = session.run(
        [session.get_outputs()[0].name],
        {session.get_inputs()[0].name: (rgb / 255).transpose(2, 0, 1)[None]},
    )[0][0, 0]
    span = float(np.ptp(output))
    return (output - output.min()) / span if span else np.zeros_like(output)


def predict_mask(img, profile="fast"):
    if profile == "portrait":
        values = _ormbg(img, model(profile))
        return Image.fromarray((values * 255).astype("uint8")).resize(
            img.size, Image.Resampling.BILINEAR
        )
    if profile == "portrait-fast":
        values = _modnet(img, model(profile))
        return Image.fromarray((values * 255).astype("uint8")).resize(
            img.size, Image.Resampling.LANCZOS
        )
    # U2NETP input and output convention from rembg (see licenses/rembg-MIT.txt).
    rgb = np.asarray(img.convert("RGB").resize((320, 320), Image.Resampling.LANCZOS))
    pixels = rgb / max(int(rgb.max()), 1)
    tensor = (
        ((pixels - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225])
        .transpose(2, 0, 1)[None]
        .astype("float32")
    )
    session = model(profile)
    output = session.run(
        [session.get_outputs()[0].name], {session.get_inputs()[0].name: tensor}
    )[0][0, 0]
    span = float(np.ptp(output))
    values = (output - output.min()) / span if span else np.zeros_like(output)
    return Image.fromarray((values * 255).astype("uint8")).resize(
        img.size, Image.Resampling.LANCZOS
    )


def close_mask(alpha, radius):
    """Grayscale closing with a disk: radius one matches the original cross."""
    from scipy import ndimage

    y, x = np.ogrid[-radius : radius + 1, -radius : radius + 1]
    result = ndimage.grey_closing(
        np.asarray(alpha), footprint=x * x + y * y <= radius * radius, mode="nearest"
    )
    return Image.fromarray(result)


def clean_bounds(alpha, clean_lower_edge, region="all"):
    if region == "largest" and alpha.getextrema()[0] == 0:
        from scipy import ndimage

        labels, count = ndimage.label(
            np.asarray(alpha) > 0, structure=np.ones((3, 3), dtype=bool)
        )
        if not count:
            return None
        if count > 1:
            # argmax returns the first raster-order component in an area tie.
            largest = int(np.bincount(labels.ravel())[1:].argmax()) + 1
            alpha = Image.fromarray(labels == largest)
    box = alpha.getbbox()
    if not box or not clean_lower_edge:
        return box
    # Remove detached specks below a clear empty row, never cut connected torso pixels.
    counts = np.count_nonzero(np.asarray(alpha.crop(box)), axis=1)
    tail = counts[::-1].cumsum()[::-1]
    eligible = (
        (counts == 0)
        & (np.arange(counts.size) >= 0.75 * counts.size)
        & (tail < alpha.width * alpha.height * 0.003)
    )
    gaps = np.flatnonzero(eligible)
    if gaps.size:
        return alpha.crop((0, 0, alpha.width, box[1] + int(gaps[0]))).getbbox()
    return box


EDGE_RADIUS = 2


def chroma(img, bg, tolerance):
    """Alpha from each pixel's distance to the background color.

    On the outer edge, where a pixel touches the background, an anti-aliased pixel
    is a blend of the background and a nearby foreground color. Its alpha is its
    position between the two, and its color is that foreground color. Returns the
    mask and those edge pixels as (rows, columns, colors), or None.
    """
    rgb = np.asarray(img)[:, :, :3]
    key = np.asarray(bg, dtype="float32")
    diff = rgb.astype("float32")
    diff -= key
    distance = np.sqrt(np.einsum("ijk,ijk->ij", diff, diff))
    del diff
    alpha = np.clip((distance - tolerance) / tolerance, 0, 1)

    def near(flags):
        # Square dilation by EDGE_RADIUS, as separable shifted ORs.
        out = flags.copy()
        for s in range(1, EDGE_RADIUS + 1):
            out[:, s:] |= flags[:, :-s]
            out[:, :-s] |= flags[:, s:]
        rows = out.copy()
        for s in range(1, EDGE_RADIUS + 1):
            out[s:] |= rows[:-s]
            out[:-s] |= rows[s:]
        return out

    edge = (
        (distance > tolerance)
        & near(distance >= 2 * tolerance)
        & near(distance <= tolerance)
    )
    ys, xs = np.nonzero(edge)
    del edge
    edges = None
    if len(ys):
        # The strongest foreground pixel in the window gives the edge's own color.
        h, w = distance.shape
        best = np.full(len(ys), -1, "float32")
        fy, fx = ys.copy(), xs.copy()
        for dy in range(-EDGE_RADIUS, EDGE_RADIUS + 1):
            for dx in range(-EDGE_RADIUS, EDGE_RADIUS + 1):
                ny = np.clip(ys + dy, 0, h - 1)
                nx = np.clip(xs + dx, 0, w - 1)
                d = distance[ny, nx]
                better = d > best
                best[better], fy[better], fx[better] = d[better], ny[better], nx[better]
        color = rgb[fy, fx].astype("float32")
        span = color - key
        position = ((rgb[ys, xs] - key) * span).sum(axis=1) / np.maximum(
            (span * span).sum(axis=1), 1e-6
        )
        alpha[ys, xs] = np.clip(position, 0, 1)
        blend = (position > 0) & (position < 1)
        edges = (ys[blend], xs[blend], color[blend].astype("uint8"))
    return Image.fromarray((alpha * 255).astype("uint8")), edges


def matte(img, s):
    alpha = img.getchannel("A")
    method = s.method
    key = ImageColor.getrgb(s.color)[:3] if s.color else None
    if method == "adaptive":
        rgb = np.asarray(img)
        border = np.concatenate(
            [rgb[0, ::4, :3], rgb[-1, ::4, :3], rgb[::4, 0, :3], rgb[::4, -1, :3]]
        )
        if key is None:
            key = np.median(border, axis=0)
        uniform = np.mean(np.linalg.norm(border - key, axis=1) <= s.tolerance) >= 0.90
        method = (
            "alpha" if alpha.getextrema()[0] < 255 else ("chroma" if uniform else "ai")
        )
    if method == "auto":
        method = "alpha" if alpha.getextrema()[0] < 255 else "chroma"
    scale = s.supersample
    size = (img.width * scale, img.height * scale)
    if scale > 1:
        budget(*size)
    if method == "ai":
        inference = (
            img.convert("RGB") if (s.enhance_edges or s.enhance_contrast) else img
        )
        if s.enhance_contrast:
            inference = ImageOps.autocontrast(inference, cutoff=1)
        if s.enhance_edges:
            inference = inference.filter(ImageFilter.UnsharpMask(2, 120, 2))
        mask = ImageChops.multiply(alpha, predict_mask(inference, s.model))
    elif method == "chroma":
        if key is None:
            key = np.median(
                [
                    img.getpixel(p)[:3]
                    for p in (
                        (0, 0),
                        (0, img.height - 1),
                        (img.width - 1, 0),
                        (img.width - 1, img.height - 1),
                    )
                ],
                axis=0,
            )
        work = img.resize(size, Image.Resampling.LANCZOS) if scale > 1 else img
        keyed, edges = chroma(work, key, s.tolerance)
        mask = ImageChops.multiply(work.getchannel("A"), keyed)
        if edges is not None and scale == 1:
            # Edge pixels take their foreground color, without the background mixed in.
            pixels = np.array(img)
            ys, xs, colors = edges
            pixels[ys, xs, :3] = colors
            img = Image.fromarray(pixels, "RGBA")
    else:
        if not (
            s.close_radius
            or s.shrink
            or s.feather
            or s.black
            or s.white != 1
            or scale > 1
        ):
            return img
        mask = alpha
    if mask.size != size:
        mask = mask.resize(size, Image.Resampling.LANCZOS)
    if s.close_radius:
        mask = close_mask(mask, s.close_radius * scale)
    if s.shrink:
        # Minimum filtering on a separable native square kernel.
        from .pixels import mask_rank

        mask = mask_rank(mask, s.shrink * scale, dilate=False)
    if s.feather:
        mask = mask.filter(ImageFilter.GaussianBlur(s.feather * scale))
    if s.black or s.white != 1:
        mask = mask.point(lambda x: (x - 255 * s.black) / (s.white - s.black))
    if scale > 1:
        mask = mask.resize(img.size, Image.Resampling.LANCZOS)
    img.putalpha(mask)
    return img
