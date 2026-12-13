import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageFilter, ImageOps

from . import config as cfg
from .model_files import inspect_model
from .pixels import ModelUnavailable, budget

_session = None
_profile = None
_sam = None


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
    # Without the arena, memory returns after each image instead of staying at the
    # largest image's peak in the long-lived model worker; speed is the same.
    opts.enable_cpu_mem_arena = False
    opts.enable_mem_pattern = False
    _session = None
    _profile = profile
    _session = ort.InferenceSession(
        str(cfg.model_path(profile)),
        sess_options=opts,
        providers=["CPUExecutionProvider"],
    )
    return _session


def _sam_sessions():
    """SAM 2.1 tiny's image encoder and prompt decoder, cached beside the mask model."""
    global _sam
    state = inspect_model("precise")
    if not state["verified"]:
        _sam = None
        raise ModelUnavailable(
            f"precise model: {state['problem']}; run '{state['repair']}'"
        )
    if _sam is None:
        try:
            import onnxruntime as ort
        except ImportError as e:
            raise ModelUnavailable("install pixmeld[ai] to enable AI cutouts") from e
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = cfg.integer("NATIVE_THREADS", 1)
        opts.inter_op_num_threads = 1
        opts.enable_cpu_mem_arena = False
        opts.enable_mem_pattern = False
        paths = [str(path) for path, *_ in cfg.model_files("precise")]
        decoder = next(p for p in paths if p.endswith("_decoder.onnx"))
        _sam = tuple(
            ort.InferenceSession(
                p, sess_options=opts, providers=["CPUExecutionProvider"]
            )
            for p in (paths[0], decoder)
        )
    return _sam


def select_object(img, mask):
    """SAM 2.1 tiny redraws the largest object in the mask, prompted with its box."""
    from scipy import ndimage

    found = np.asarray(mask) > 128
    labels, count = ndimage.label(found)
    if not count:
        return mask
    largest = 1 + int(np.argmax(ndimage.sum(found, labels, range(1, count + 1))))
    ys, xs = np.nonzero(labels == largest)
    w, h = img.size
    pad = 0.02 * max(w, h)
    box = (
        max(xs.min() - pad, 0) * 1024 / w,
        max(ys.min() - pad, 0) * 1024 / h,
        min(xs.max() + pad, w - 1) * 1024 / w,
        min(ys.max() + pad, h - 1) * 1024 / h,
    )
    encoder, decoder = _sam_sessions()
    rgb = np.asarray(
        img.convert("RGB").resize((1024, 1024), Image.Resampling.BILINEAR),
        dtype="float32",
    )
    pixels = ((rgb / 255 - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]).astype(
        "float32"
    )
    embeddings = encoder.run(None, {"pixel_values": pixels.transpose(2, 0, 1)[None]})
    scores, candidates, _ = decoder.run(
        None,
        {
            "input_points": np.zeros((1, 1, 0, 2), "float32"),
            "input_labels": np.zeros((1, 1, 0), "int64"),
            "input_boxes": np.array([[box]], "float32"),
            **{f"image_embeddings.{i}": e for i, e in enumerate(embeddings)},
        },
    )
    logits = candidates[0, 0, int(np.argmax(scores[0, 0]))].astype("float32")
    sized = np.asarray(
        Image.fromarray(logits, "F").resize(img.size, Image.Resampling.BILINEAR)
    )
    return Image.fromarray(((sized > 0) * 255).astype("uint8"))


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


# Edge refinement works on at most this many pixels; larger photos are refined at a
# reduced size and the result is enlarged inside the edge band only.
REFINE_PIXELS = 1_500_000
# Half-width of the band around the model's edge, as a share of the long side.
REFINE_BAND = 0.005
# Most band pixels solved at once. Memory and solve time grow with the band, not
# the photo, so a mask with many edges is refined smaller, or left as it is.
REFINE_UNKNOWN = 100_000


def _closed_form(rgb, unknown, known):
    """Closed-form matting (Levin, Lischinski and Weiss, 2008) for the unknown pixels.

    Follows pymatting's estimate_alpha_cf (MIT, see licenses/pymatting-MIT.txt) with
    3 x 3 windows and epsilon 1e-7, but builds the matting Laplacian only for windows
    that touch an unknown pixel and solves for those pixels with the others fixed.
    """
    from scipy import ndimage, sparse
    from scipy.sparse.linalg import splu

    h, w, _ = rgb.shape
    centers = ndimage.binary_dilation(unknown, np.ones((3, 3), bool))
    centers[[0, -1], :] = False
    centers[:, [0, -1]] = False
    cy, cx = np.nonzero(centers)
    offsets = [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1)]
    index = np.stack([(cy + dy) * w + (cx + dx) for dy, dx in offsets], axis=1)
    # Number only the pixels these windows touch.
    pixels, local = np.unique(index, return_inverse=True)
    local = local.reshape(index.shape).astype("int32")
    n = len(pixels)
    flat = rgb.reshape(-1, 3)
    parts = []
    # In chunks, so the 9 x 9 weights of every window never exist at once; each
    # chunk is summed down to its distinct pixel pairs before the next one.
    for start in range(0, len(index), 16384):
        part = slice(start, start + 16384)
        window = flat[index[part]]
        diff = window - window.mean(axis=1, keepdims=True)
        cov = diff.transpose(0, 2, 1) @ diff / 9 + np.eye(3) * (1e-7 / 9)
        weights = (1 + (diff @ np.linalg.inv(cov)) @ diff.transpose(0, 2, 1)) / 9
        rows = np.repeat(local[part], 9, axis=1).ravel()
        cols = np.tile(local[part], (1, 9)).ravel()
        chunk = sparse.coo_matrix((weights.ravel(), (rows, cols)), shape=(n, n))
        parts.append(chunk.tocsr().tocoo())
    W = sparse.coo_matrix(
        (
            np.concatenate([c.data for c in parts]),
            (
                np.concatenate([c.row for c in parts]),
                np.concatenate([c.col for c in parts]),
            ),
        ),
        shape=(n, n),
    ).tocsr()
    L = (sparse.diags(np.asarray(W.sum(axis=1)).ravel()) - W).tocsr()
    is_unknown = unknown.ravel()[pixels]
    u, k = np.flatnonzero(is_unknown), np.flatnonzero(~is_unknown)
    b = -L[u][:, k] @ known.ravel()[pixels[k]]
    # The system is symmetric: SuperLU's symmetric mode solves it about 3x faster.
    solver = splu(
        L[u][:, u].tocsc(),
        permc_spec="MMD_AT_PLUS_A",
        options={"SymmetricMode": True},
    )
    alpha = np.clip(solver.solve(b), 0, 1)
    # Unknown pixels come in the same order as np.flatnonzero(unknown).
    return alpha


def _band(photo, mask, size):
    from scipy import ndimage

    if size != photo.size:
        photo = photo.resize(size, Image.Resampling.BILINEAR)
        mask = mask.resize(size, Image.Resampling.BILINEAR)
    m = np.asarray(mask, dtype="float64") / 255
    r = max(2, round(REFINE_BAND * max(size)))
    square = np.ones((2 * r + 1, 2 * r + 1), bool)
    fg = ndimage.binary_erosion(m >= 0.5, square)
    bg = ndimage.binary_erosion(m < 0.5, square)
    return photo, fg, bg, ~(fg | bg)


def refine_edges(img, mask):
    """Re-estimate alpha in a narrow band around the mask's edge from the photo."""
    w, h = img.size
    scale = min(1.0, (REFINE_PIXELS / (w * h)) ** 0.5)
    for _ in range(3):
        small = (max(1, round(w * scale)), max(1, round(h * scale)))
        photo, fg, bg, unknown = _band(img.convert("RGB"), mask, small)
        count = int(unknown.sum())
        if count <= REFINE_UNKNOWN:
            break
        # The band's area shrinks with the square of the size.
        scale *= 0.95 * (REFINE_UNKNOWN / count) ** 0.5
    else:
        return mask
    if not count or not fg.any() or not bg.any():
        return mask
    ys, xs = np.nonzero(unknown)
    y0, y1 = max(ys.min() - 2, 0), min(ys.max() + 3, fg.shape[0])
    x0, x1 = max(xs.min() - 2, 0), min(xs.max() + 3, fg.shape[1])
    # The crop keeps two known pixels around the band, except at the photo's own
    # edge, where only windows inside the photo count, as in pymatting.
    crop = np.asarray(photo, dtype="float64")[y0:y1, x0:x1] / 255
    band = unknown[y0:y1, x0:x1]
    solved = fg[y0:y1, x0:x1].astype("float64")
    solved[band] = _closed_form(crop, band, solved)
    refined = fg.astype("float64")
    refined[y0:y1, x0:x1] = solved
    result = Image.fromarray((refined * 255).round().astype("uint8"))
    if result.size == img.size:
        return result
    # Enlarge the refined band and keep the original mask everywhere else.
    big = np.asarray(result.resize(img.size, Image.Resampling.BILINEAR))
    near = (
        np.asarray(
            Image.fromarray(unknown.astype("uint8") * 255).resize(
                img.size, Image.Resampling.BILINEAR
            )
        )
        > 0
    )
    out = np.asarray(mask).copy()
    out[near] = big[near]
    return Image.fromarray(out)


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
        if s.precise:
            mask = ImageChops.multiply(alpha, select_object(img, mask))
        if s.refine_edges:
            mask = refine_edges(img, mask)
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
