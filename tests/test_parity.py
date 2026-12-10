import io
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from pydantic import ValidationError

from pixmeld import config
from pixmeld.api import app
from pixmeld.engine import BadImage, render
from pixmeld.recipe import Recipe


def pixels(im, *ops, output=None, background=None, source_format="PNG"):
    f = io.BytesIO()
    im.save(f, source_format)
    r = Recipe.model_validate({"operations": list(ops), "output": output or {}})
    return Image.open(io.BytesIO(render(f.getvalue(), r, background)))


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_resize_modes(fmt):
    im = Image.new("RGB", (60, 30), "red")
    for args, expected in [
        ({"width": 15}, (15, 8)),
        ({"height": 12}, (24, 12)),
        ({"width": 320, "shrink_only": True}, im.size),
    ]:
        out = pixels(im, {"op": "resize", **args}, source_format=fmt)
        assert out.size == expected
    assert pixels(im, {"op": "rotate", "degrees": 90, "expand": False}).size == im.size


def test_lossless_and_additive():
    im = Image.new("RGBA", (3, 4), (20, 50, 80, 200))
    out = pixels(
        im,
        {"op": "adjust", "lighten": 0.2},
        output={"format": "webp", "lossless": True},
    )
    assert out.getpixel((1, 1)) == (71, 101, 131, 200)


def test_refinement_logo_padding_budget(monkeypatch):
    im = Image.new("RGBA", (64, 64))
    ImageDraw.Draw(im).rectangle((10, 10, 53, 53), fill="black")
    out = pixels(
        im,
        {
            "op": "logo.v1",
            "trim": False,
            "padding": 3,
            "cutout": {
                "method": "alpha",
                "shrink": 1,
                "feather": 0.3,
                "supersample": 2,
                "black": 0.15,
                "white": 0.85,
            },
        },
    )
    assert out.size == (70, 70)
    assert out.getpixel((13, 13))[3] == 0 and out.getpixel((25, 25))[3] == 255
    monkeypatch.setattr(config, "MAX_PIXELS", 64**2)
    with pytest.raises(BadImage):
        pixels(im, {"op": "cutout", "supersample": 2})


def test_background_only_and_shadow():
    im = Image.new("RGBA", (5, 5), "red")
    f = io.BytesIO()
    Image.new("RGB", (20, 10), "blue").save(f, "PNG")
    out = pixels(
        im,
        {
            "op": "canvas",
            "width": 40,
            "height": 40,
            "background": "#000000",
            "background_asset": "background",
            "background_fit": "contain",
            "background_opacity": 0.5,
            "background_tint": "#00ff00ff",
            "background_blur": 1,
            "position": "bottom-left",
            "margin": 2,
            "scale": 0.25,
            "shadow": {
                "dx": 12,
                "dy": 0,
                "blur": 0,
                "color": "#ffffff",
                "opacity": 0.5,
            },
        },
        background=f.getvalue(),
    )
    assert out.getpixel((30, 0)) == (0, 0, 0, 255)
    assert out.getpixel((30, 15)) == (0, 128, 0, 255)
    assert out.getpixel((4, 31)) == (255, 0, 0, 255)
    assert out.getpixel((16, 33)) == (128, 128, 128, 255)


def test_adaptive_routing_and_preprocessing(monkeypatch):
    from pixmeld import masks

    im = Image.new("RGB", (50, 50), "white")
    ImageDraw.Draw(im).rectangle((10, 10, 39, 39), fill="#998877")
    spec = {
        "op": "cutout",
        "method": "adaptive",
        "model": "quality",
        "enhance_edges": True,
        "enhance_contrast": True,
    }
    assert Recipe(operations=[spec]).lane == "model"
    assert pixels(im, spec).getpixel((0, 0))[-1] == 0
    called = []

    def predict(rgb, profile):
        called.append(profile)
        return Image.new("L", rgb.size, 128)

    monkeypatch.setattr(masks, "predict_mask", predict)
    ImageDraw.Draw(im).line((0, 0, 49, 0), fill="black", width=3)
    assert pixels(im, spec).getpixel((25, 25)) == (153, 136, 119, 128)
    assert called == ["quality"]


def test_lower_edge_and_source_canvas():
    im = Image.new("RGBA", (60, 60))
    d = ImageDraw.Draw(im)
    d.rectangle((5, 5, 45, 46), fill="red")
    d.point((50, 55), fill="red")
    assert pixels(im, {"op": "trim", "clean_lower_edge": True}).size == (41, 42)
    out = pixels(
        im,
        {
            "op": "portrait.v1",
            "clean_lower_edge": True,
            "cutout": {"method": "alpha"},
            "layout": {
                "width": "source",
                "height": "source",
                "background": "#00000000",
                "position": "left-out",
                "shoulder_crop": 0,
                "headroom": 0.25,
                "fill_below_headroom": True,
            },
        },
    )
    assert out.size == im.size and out.getchannel("A").getbbox()[1:4:2] == (15, 60)


@pytest.mark.parametrize(
    "op",
    [
        {"op": "resize"},
        {"op": "resize", "width": 20, "fit": "cover"},
        {"op": "cutout", "white": 0.1, "black": 0.2},
        {"op": "cutout", "method": "alpha", "model": "quality"},
        {"op": "canvas", "fill_below_headroom": True},
        {"op": "canvas", "background_blur": 4},
    ],
)
def test_bad_options(op):
    with pytest.raises(ValidationError):
        Recipe(operations=[op])


def test_every_public_op_executes():
    im = Image.new("RGB", (24, 24), "white")
    ImageDraw.Draw(im).rectangle((4, 4, 19, 19), fill="green")
    examples = {
        "resize": {"height": 10},
        "crop": {"width": 8, "height": 8, "x": 1, "y": 1},
        "flip": {},
        "rotate": {"degrees": 15},
        "cutout": {},
        "close_mask": {},
        "remove-background.v1": {"cutout": {"method": "chroma"}},
        "enhance.v1": {},
        "pad": {"pixels": 2},
        "trim": {},
        "canvas": {"width": 24, "height": 24},
        "adjust": {"opacity": 0.5},
        "effect": {"kind": "local_contrast"},
        "tint": {"color": "#fefefe"},
        "portrait.v1": {"cutout": {"method": "chroma"}},
        "logo.v1": {},
    }
    union = Recipe.model_json_schema()["properties"]["operations"]["items"][
        "discriminator"
    ]["mapping"]
    assert examples.keys() == union.keys()
    for op, fields in examples.items():
        pixels(im, {"op": op, **fields}).verify()
    for f in Path("examples").glob("*.v1.json"):
        rec = Recipe.model_validate_json(f.read_bytes())
        out = pixels(im, *rec.operations, output=rec.output)
        assert out.size == im.size


def test_remote_and_upload_output_contract(tmp_path, monkeypatch):
    monkeypatch.setenv("PIXMELD_DATA", str(tmp_path))
    img = Image.new("RGBA", (8, 8), (100, 70, 20, 255))
    f = io.BytesIO()
    img.save(f, "PNG")
    monkeypatch.setattr("pixmeld.api.fetch", lambda url: f.getvalue())
    recipe = {"output": {"format": "auto"}}
    with TestClient(app) as c:
        spec = c.get("/openapi.json").json()
        assert spec["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"
        assert spec["paths"]["/v1/jobs"]["post"]["responses"]["202"]["content"][
            "application/json"
        ]["schema"]["$ref"].endswith("/JobStatus")
        for remote, kind in [(True, "jpeg"), (False, "png")]:
            rec = (
                recipe
                if remote
                else recipe | {"operations": [{"op": "adjust", "opacity": 0.5}]}
            )
            args = (
                {"json": {"source": "https://fixtures.example/photo", "recipe": rec}}
                if remote
                else {
                    "files": {"file": ("a.png", f.getvalue())},
                    "data": {"recipe": json.dumps(rec)},
                }
            )
            sync = c.post("/v1/render", **args)
            key = c.post("/v1/jobs", **args).json()["status_url"]
            for _ in range(120):
                if c.get(key).json()["state"] == "succeeded":
                    break
                time.sleep(0.025)
            res = c.get(key + "/result")
            assert sync.status_code == res.status_code == 200
            assert (
                res.content == sync.content
                and res.headers["content-type"] == "image/" + kind
            )
            assert res.headers["content-disposition"].endswith(kind + '"')
            assert Image.open(io.BytesIO(res.content)).format.lower() == kind
        missing = c.post(
            "/v1/render",
            files={"file": ("x.png", f.getvalue())},
            data={
                "recipe": json.dumps(
                    {
                        "operations": [
                            {"op": "cutout", "method": "ai", "model": "quality"}
                        ]
                    }
                )
            },
        )
        assert missing.status_code == 503 and "fetch quality" in missing.text


def test_canvas_aspect_and_outline():
    im = Image.new("RGBA", (30, 60), "black")
    ImageDraw.Draw(im).rectangle((10, 20, 20, 45), fill="white")
    out = pixels(im, {"op": "canvas", "width": 40, "height": "aspect"})
    assert out.size == (40, 80)
    edges = pixels(im, {"op": "effect", "kind": "edge_outline"})
    assert edges.getpixel((10, 20))[:3] == (255, 255, 255)
    assert edges.getpixel((15, 35))[:3] == (0, 0, 0)


def test_idempotent_retry_from_before_new_defaults(tmp_path):
    import hashlib

    from pixmeld.store import Store

    store = Store(tmp_path)
    store.init()
    old = '{"version":1,"operations":[{"op":"resize","width":10,"height":10,"fit":"contain"}],"output":{"format":"png","quality":85}}'
    recipe = Recipe.model_validate_json(old)
    key = store.submit("a", "request", recipe, b"input", None)["id"]
    digest = hashlib.sha256(
        b"".join(hashlib.sha256(a).digest() for a in (b"input", b"", old.encode()))
    ).hexdigest()
    with store.connect(True) as db:
        db.execute("UPDATE jobs SET recipe=?,digest=? WHERE id=?", (old, digest, key))
    assert store.submit("a", "request", recipe, b"input", None)["id"] == key


def test_lossless_thin_antialiased_logo():
    im = Image.new("RGBA", (22, 18))
    d = ImageDraw.Draw(im)
    d.line([(6, 15), (10, 2), (14, 15)], fill=(23, 67, 119, 255), width=1)
    d.line((8, 11, 12, 11), fill=(23, 67, 119, 128), width=1)
    out = pixels(
        im,
        {"op": "logo.v1", "trim": False, "padding": 0},
        output={"format": "webp", "lossless": True},
    )
    assert im.tobytes() == out.convert("RGBA").tobytes()
