import hashlib
import io
import sys

import numpy as np
import pytest
from PIL import Image, ImageFilter

from pixmeld import cli, config, masks
from pixmeld.preflight import DeploymentError, check
from pixmeld.recipe import Recipe


def cutout(op):
    return Recipe.model_validate({"operations": [op]}).operations[0].cutout


def test_portraits_default_to_the_portrait_model():
    assert cutout({"op": "portrait.v1"}).model == "portrait"
    assert cutout({"op": "portrait.v1", "cutout": {"method": "adaptive"}}).model == (
        "portrait"
    )
    faster = {"op": "portrait.v1", "cutout": {"method": "ai", "model": "portrait-fast"}}
    assert cutout(faster).model == "portrait-fast"
    explicit = {"op": "portrait.v1", "cutout": {"method": "ai", "model": "quality"}}
    assert cutout(explicit).model == "quality"
    chroma = cutout({"op": "portrait.v1", "cutout": {"method": "chroma"}})
    assert chroma.method == "chroma" and chroma.model == "fast"
    # Objects keep u2net.
    assert cutout({"op": "remove-background.v1"}).model == "fast"
    saved = Recipe.model_validate({"operations": [{"op": "portrait.v1"}]})
    again = Recipe.model_validate_json(saved.model_dump_json())
    assert again.operations[0].cutout.model == "portrait"


class FakeSession:
    """Records the input tensor and returns -0.5 on the left half, 1.5 on the right."""

    class Port:
        name = "input"

    def __init__(self):
        self.seen = {}

    def get_inputs(self):
        return [self.Port()]

    def get_outputs(self):
        return [self.Port()]

    def run(self, names, feeds):
        x = feeds["input"]
        self.seen["shape"], self.seen["range"] = (
            x.shape,
            (float(x.min()), float(x.max())),
        )
        out = np.full((1, 1) + x.shape[2:], 1.5, "float32")
        out[..., : x.shape[3] // 2] = -0.5
        return [out]


def half_black():
    img = Image.new("RGB", (1200, 800), "white")
    img.paste((0, 0, 0), (0, 0, 600, 800))
    return img


def test_portrait_model_input_and_output(monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(masks, "model", lambda profile: session)
    mask = masks.predict_mask(half_black(), "portrait")
    # ormbg: a 1024 x 1024 input with pixels in 0..1.
    assert session.seen["shape"] == (1, 3, 1024, 1024)
    assert session.seen["range"] == (0.0, 1.0)
    # Its output is stretched to 0..1, then sized to the photo.
    assert mask.size == (1200, 800)
    assert mask.getpixel((100, 400)) == 0 and mask.getpixel((1100, 400)) == 255


def test_portrait_fast_model_input_and_output(monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(masks, "model", lambda profile: session)
    mask = masks.predict_mask(half_black(), "portrait-fast")
    # MODNet: long side 768, both sides multiples of 32, pixels scaled to -1..1.
    assert session.seen["shape"] == (1, 3, 512, 768)
    assert session.seen["range"] == (-1.0, 1.0)
    # The output is clipped to 0..1 without stretching, then sized to the photo.
    assert mask.size == (1200, 800)
    assert mask.getpixel((100, 400)) == 0 and mask.getpixel((1100, 400)) == 255


def test_model_fetch_defaults_to_fast_and_portrait(monkeypatch):
    fetched = []
    monkeypatch.setattr(cli, "fetch_model", fetched.append)
    monkeypatch.setattr(sys, "argv", ["pixmeld", "model", "fetch"])
    cli.main()
    assert fetched == ["fast", "portrait"]
    monkeypatch.setattr(sys, "argv", ["pixmeld", "model", "fetch", "quality"])
    cli.main()
    assert fetched[-1] == "quality"


def test_portrait_model_download_is_pinned(tmp_path, monkeypatch, capsys):
    data = b"ormbg weights"
    monkeypatch.setenv("U2NET_HOME", str(tmp_path))
    monkeypatch.setitem(
        config.MODELS,
        "portrait",
        ("ormbg", hashlib.sha256(data).hexdigest(), len(data)),
    )
    urls = []

    def urlopen(url, timeout):
        urls.append(url)
        return io.BytesIO(data)

    monkeypatch.setattr(cli.urllib.request, "urlopen", urlopen)
    cli.fetch_model("portrait")
    assert urls == [config.MODEL_URLS["portrait"]]
    assert "6253b318240ef7a8670017b88d242f9f87f5abeb" in urls[0]
    assert (tmp_path / "ormbg.onnx").read_bytes() == data


def test_preflight_knows_the_portrait_model(tmp_path, monkeypatch):
    monkeypatch.setenv("PIXMELD_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("U2NET_HOME", str(tmp_path / "weights"))
    monkeypatch.setenv("PIXMELD_REQUIRED_MODELS", "portrait")
    with pytest.raises(DeploymentError, match="pixmeld model fetch portrait"):
        check()
    monkeypatch.setenv("PIXMELD_REQUIRED_MODELS", "huge")
    with pytest.raises(
        DeploymentError, match="one of fast, quality, portrait, portrait-fast, precise"
    ):
        check()


def soft_disk(size, radius, center):
    """A disk's exact anti-aliased coverage, as alpha in 0..1."""
    y, x = np.mgrid[0 : size[1], 0 : size[0]]
    d = np.hypot(x - center[0], y - center[1])
    return np.clip(radius + 0.5 - d, 0, 1)


def test_refine_edges_moves_a_blurry_mask_toward_the_true_edge():
    truth = soft_disk((240, 200), 70, (120, 100))
    fg, bg = np.array([200, 60, 40.0]), np.array([30, 120, 200.0])
    photo = Image.fromarray(
        (fg * truth[..., None] + bg * (1 - truth[..., None])).astype("uint8")
    )
    rough = soft_disk((240, 200), 72, (121, 100))  # a model's slightly wrong outline
    blurry = Image.fromarray((rough * 255).astype("uint8")).filter(
        ImageFilter.GaussianBlur(3)
    )
    refined = masks.refine_edges(photo, blurry)
    error = lambda m: np.abs(np.asarray(m, dtype="float64") / 255 - truth).mean()  # noqa: E731
    assert refined.size == blurry.size
    assert error(refined) < error(blurry) / 2


def test_refine_edges_leaves_masks_without_an_edge_alone():
    photo = Image.new("RGB", (60, 40), "gray")
    for fill in (0, 255):
        flat = Image.new("L", (60, 40), fill)
        assert masks.refine_edges(photo, flat) is flat


def test_refine_edges_on_a_large_photo_changes_only_the_edge(monkeypatch):
    monkeypatch.setattr(masks, "REFINE_PIXELS", 40_000)
    truth = soft_disk((400, 300), 100, (200, 150))
    photo = Image.fromarray((np.stack([truth * 220] * 3, -1) + 20).astype("uint8"))
    mask = Image.fromarray(
        (soft_disk((400, 300), 104, (200, 150)) * 255).astype("uint8")
    )
    refined = masks.refine_edges(photo, mask)
    assert refined.size == mask.size
    a, b = np.asarray(refined, dtype=int), np.asarray(mask, dtype=int)
    assert a[150, 200] == b[150, 200] == 255 and a[5, 5] == b[5, 5] == 0
    assert (a != b).any()


def test_ai_cutouts_refine_edges_unless_turned_off(monkeypatch):
    calls = []
    monkeypatch.setattr(
        masks, "predict_mask", lambda img, profile: Image.new("L", img.size, 255)
    )
    monkeypatch.setattr(
        masks, "refine_edges", lambda img, mask: calls.append(img.size) or mask
    )
    img = Image.new("RGBA", (20, 10), "white")
    for spec in ({"method": "ai"}, {"method": "ai", "refine_edges": False}):
        step = Recipe.model_validate(
            {"operations": [{"op": "cutout", **spec}]}
        ).operations[0]
        masks.matte(img.copy(), step)
    # Only the default cutout was refined.
    assert calls == [(20, 10)]


def test_refine_edges_bounds_the_band(monkeypatch):
    monkeypatch.setattr(masks, "REFINE_UNKNOWN", 10_000)
    solved = []
    real = masks._closed_form

    def spy(rgb, unknown, known):
        solved.append(int(unknown.sum()))
        return real(rgb, unknown, known)

    monkeypatch.setattr(masks, "_closed_form", spy)
    # One long edge: refined at a smaller size so the band fits the cap.
    truth = soft_disk((1000, 1000), 400, (500, 500))
    photo = Image.fromarray((np.stack([truth * 200] * 3, -1) + 30).astype("uint8"))
    mask = Image.fromarray(
        (soft_disk((1000, 1000), 404, (500, 500)) * 255).astype("uint8")
    )
    assert masks.refine_edges(photo, mask).size == (1000, 1000)
    assert solved and max(solved) <= 10_000
    # Nearly all edge, even when smaller: the mask is left as it is.
    y, x = np.mgrid[0:300, 0:400]
    board = Image.fromarray((((x // 20) + (y // 20)) % 2 * 255).astype("uint8"))
    assert masks.refine_edges(board.convert("RGB"), board) is board
    assert max(solved) <= 10_000


def test_a_model_with_several_files_is_fetched_and_checked_whole(tmp_path, monkeypatch):
    monkeypatch.setenv("U2NET_HOME", str(tmp_path))
    blobs = {"main": b"encoder graph", "extra": b"encoder weights"}
    digest = {k: hashlib.sha256(v).hexdigest() for k, v in blobs.items()}
    monkeypatch.setitem(config.MODELS, "precise", ("sam/encoder", digest["main"], 13))
    monkeypatch.setitem(config.MODEL_URLS, "precise", "https://models.example/main")
    monkeypatch.setitem(
        config.EXTRA_MODEL_FILES,
        "precise",
        (
            (
                "sam/encoder.onnx_data",
                "https://models.example/extra",
                digest["extra"],
                15,
            ),
        ),
    )
    monkeypatch.setattr(
        cli.urllib.request,
        "urlopen",
        lambda url, timeout: io.BytesIO(blobs[url.rsplit("/", 1)[1]]),
    )
    from pixmeld.model_files import inspect_model

    assert inspect_model("precise")["problem"] == "file missing"
    cli.fetch_model("precise")
    assert (tmp_path / "sam/encoder.onnx").read_bytes() == blobs["main"]
    assert (tmp_path / "sam/encoder.onnx_data").read_bytes() == blobs["extra"]
    assert inspect_model("precise")["verified"]
    (tmp_path / "sam/encoder.onnx_data").write_bytes(b"x" * 15)
    state = inspect_model("precise")
    assert state["problem"] == "checksum mismatch"
    assert state["repair"] == "pixmeld model fetch precise"


def test_select_object_prompts_sam_with_the_mask_box(monkeypatch):
    seen = {}

    class Encoder:
        def run(self, names, feeds):
            x = feeds["pixel_values"]
            seen["pixels"] = x.shape
            return [np.zeros((1, 32, 256, 256), "float32")] * 3

    class Decoder:
        def run(self, names, feeds):
            seen["box"] = feeds["input_boxes"]
            logits = np.full((1, 1, 3, 256, 256), -5.0, "float32")
            logits[0, 0, 1, 64:192, 64:192] = 5.0  # the best-scoring candidate
            return [np.array([[[0.2, 0.9, 0.5]]], "float32"), logits, None]

    monkeypatch.setattr(masks, "_sam_sessions", lambda: (Encoder(), Decoder()))
    img = Image.new("RGB", (400, 200), "white")
    mask = Image.new("L", (400, 200), 0)
    mask.paste(255, (100, 50, 300, 150))
    picked = masks.select_object(img, mask)
    assert seen["pixels"] == (1, 3, 1024, 1024)
    # The box is the mask's bounds, padded by 2% of the long side, in 1024 x 1024.
    x0, y0, x1, y1 = seen["box"][0, 0]
    assert abs(x0 - 92 * 1024 / 400) < 1 and abs(y1 - 157 * 1024 / 200) < 1
    # The best candidate, scaled to the photo and cut at zero.
    assert picked.size == (400, 200)
    assert picked.getpixel((200, 100)) == 255 and picked.getpixel((20, 20)) == 0
    assert masks.select_object(img, Image.new("L", (400, 200), 0)).getbbox() is None


def test_precise_is_an_ai_cutout_option(monkeypatch):
    with pytest.raises(ValueError, match="precise"):
        cutout(
            {
                "op": "remove-background.v1",
                "cutout": {"method": "chroma", "precise": True},
            }
        )
    assert cutout({"op": "remove-background.v1"}).precise is False
    calls = []
    monkeypatch.setattr(
        masks, "predict_mask", lambda img, profile: Image.new("L", img.size, 255)
    )
    monkeypatch.setattr(
        masks, "select_object", lambda img, mask: calls.append(1) or mask
    )
    img = Image.new("RGBA", (20, 10), "white")
    for spec in ({"method": "ai"}, {"method": "ai", "precise": True}):
        step = Recipe.model_validate(
            {"operations": [{"op": "cutout", **spec}]}
        ).operations[0]
        masks.matte(img.copy(), step)
    assert calls == [1]


def test_model_identity_on_windows_uses_fields_that_agree(monkeypatch):
    from types import SimpleNamespace

    from pixmeld import model_files

    by_path = SimpleNamespace(
        st_dev=1, st_ino=2, st_size=10, st_mtime_ns=5, st_ctime_ns=7
    )
    by_handle = SimpleNamespace(
        st_dev=9, st_ino=0, st_size=10, st_mtime_ns=5, st_ctime_ns=8
    )
    monkeypatch.setattr(model_files, "WINDOWS", True)
    assert model_files._identity(by_path) == model_files._identity(by_handle)
    monkeypatch.setattr(model_files, "WINDOWS", False)
    assert model_files._identity(by_path) != model_files._identity(by_handle)


def test_model_check_works_with_the_windows_identity(tmp_path, monkeypatch):
    from pixmeld import model_files

    data = b"model bytes"
    monkeypatch.setenv("U2NET_HOME", str(tmp_path))
    monkeypatch.setitem(
        config.MODELS, "fast", ("u2netp", hashlib.sha256(data).hexdigest(), len(data))
    )
    monkeypatch.setattr(model_files, "WINDOWS", True)
    model_files._check.cache_clear()
    (tmp_path / "u2netp.onnx").write_bytes(data)
    assert model_files.inspect_model("fast")["verified"]
    (tmp_path / "u2netp.onnx").write_bytes(b"x")
    assert model_files.inspect_model("fast")["problem"] == "size mismatch"
