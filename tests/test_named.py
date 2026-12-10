"""Public shortcuts use the same validated recipes as render and durable jobs."""

import io
import json
import time

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from pixmeld.api import app
from pixmeld.engine import render
from pixmeld.recipe import Recipe


def fixture():
    # The green speck is wider than the soft subject but has less area.
    image = Image.new("RGBA", (22, 18), (45, 60, 70, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 2, 5, 8), fill=(45, 60, 70, 192))
    draw.point((2, 5), fill=(45, 60, 70, 0))
    draw.line((8, 13, 20, 13), fill="green")
    return image


def encode(image):
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def run(image, steps):
    return Image.open(io.BytesIO(render(encode(image), Recipe(operations=steps))))


def test_trim_region_area_margin_padding_and_eight_connectivity():
    image = fixture()
    step = {"op": "trim", "region": "largest", "margin": 2, "padding": 1}
    out = run(image, [step])
    assert out.size == (10, 13)
    assert out.getpixel((1, 3)) == (45, 60, 70, 192)
    assert out.getpixel((0, 3))[-1] == 0
    assert run(image, [{"op": "trim"}]).size == (21, 12)
    diag = Image.new("RGBA", (12, 12))
    d = ImageDraw.Draw(diag)
    for k in range(5):
        d.point((k, k), fill="white")
    d.line((8, 0, 8, 3), fill="red")
    assert run(diag, [{"op": "trim", "region": "largest"}]).size == (5, 5)
    d.rectangle((0, 0, 11, 11), fill=(0, 0, 0, 0))
    assert run(diag, [{"op": "trim", "region": "largest"}]).size == diag.size


def test_closing_fills_pinhole_preserves_soft_mask_and_logo_defaults():
    image = fixture()
    assert run(image, [{"op": "close_mask"}]).getpixel((2, 5)) == (45, 60, 70, 192)
    assert run(
        image, [{"op": "cutout", "method": "alpha", "close_radius": 1}]
    ).getpixel((2, 5)) == (45, 60, 70, 192)
    logo = {
        "op": "logo.v1",
        "trim_region": "largest",
        "padding": 0,
        "cutout": {"method": "alpha"},
    }
    logo_out = run(image, [logo])
    assert logo_out.size == (6, 7) and logo_out.getpixel((2, 3))[-1] == 0
    bg = run(
        image,
        [
            {
                "op": "remove-background.v1",
                "cutout": {"method": "alpha", "close_radius": 1},
            }
        ],
    )
    assert bg.size == (6, 7) and bg.getpixel((2, 3))[-1] == 192


def test_named_endpoints_match_recipe_transport_and_auth(tmp_path, monkeypatch):
    monkeypatch.setenv("PIXMELD_DATA", str(tmp_path))
    monkeypatch.setenv("PIXMELD_API_KEYS", "named-test")
    source = encode(fixture())
    seen = []

    def fetch(url):
        seen.append(url)
        return source

    monkeypatch.setattr("pixmeld.api.fetch", fetch)
    files = {"file": ("source.png", source, "image/png")}
    headers = {"Authorization": "Bearer named-test"}
    cases = {
        "resize": ("resize", {"width": 11}),
        "thumbnail": ("resize", {"width": 150, "height": 150, "shrink_only": True}),
        "crop": ("crop", {"x": 0, "y": 0, "width": 5, "height": 5}),
        "rotate": ("rotate", {"degrees": 90}),
        "flip": ("flip", {}),
        "adjust": ("adjust", {"opacity": 0.5}),
        "effect": ("effect", {"kind": "grayscale"}),
        "enhance": ("enhance.v1", {"style": "detail"}),
        "close-mask": ("close_mask", {}),
        "trim": ("trim", {"region": "largest"}),
        "logo": ("logo.v1", {"trim_region": "largest"}),
        "canvas": (
            "canvas",
            {"width": 64, "height": 64, "background_asset": "background"},
        ),
        "portrait": (
            "portrait.v1",
            {"cutout": {"method": "alpha"}, "layout": {"width": 64, "height": 64}},
        ),
        "remove-background": (
            "remove-background.v1",
            {"cutout": {"method": "alpha", "close_radius": 1}},
        ),
    }
    with TestClient(app) as c:
        paths = c.get("/openapi.json").json()["paths"]
        assert {
            k.split("/")[-1] for k in paths if k.startswith("/v1/images/")
        } == cases.keys()
        assert c.post("/v1/images/trim", files=files).status_code == 401
        for slug, (op, options) in cases.items():
            body_inputs = (
                files
                if slug != "canvas"
                else files | {"background": ("bg.png", source, "image/png")}
            )
            prefix = "/v1/images/" + slug
            response = c.post(
                prefix,
                headers=headers,
                files=body_inputs,
                data={
                    "options": json.dumps(options),
                    "output": '{"format":"webp","lossless":true}',
                },
            )
            recipe = {
                "operations": [{"op": op, **options}],
                "output": {"format": "webp", "lossless": True},
            }
            expected = c.post(
                "/v1/render",
                headers=headers,
                files=body_inputs,
                data={"recipe": json.dumps(recipe)},
            )
            assert expected.status_code == response.status_code == 200, (
                slug,
                response.text[:120] if response.status_code != 200 else "",
            )
            assert (
                response.headers["content-type"] == "image/webp"
                and response.content == expected.content
            )
        url = "https://assets.example/test.png"
        remote = c.post(
            "/v1/images/trim",
            headers=headers,
            json={"source": url, "options": {"region": "largest"}},
        )
        assert remote.status_code == 200 and seen == [url]
        recipe = {"operations": [{"op": "trim", "region": "largest"}]}
        job = c.post(
            "/v1/jobs",
            headers=headers,
            files=files,
            data={"recipe": json.dumps(recipe)},
        ).json()
        for _ in range(200):
            job = c.get(job["status_url"], headers=headers).json()
            if job["state"] != "running" and job["state"] != "queued":
                break
            time.sleep(0.025)
        assert job["state"] == "succeeded"
        assert c.get(job["result_url"], headers=headers).content == remote.content
        assert (
            c.post("/v1/images/close-mask", headers=headers, files=files).status_code
            == 200
        )
        assert (
            c.post("/v1/images/resize", headers=headers, files=files).status_code == 422
        )
        assert (
            c.post(
                "/v1/images/trim",
                headers=headers,
                json={"source": url, "options": {"region": "other"}},
            ).status_code
            == 422
        )
        assert seen == [url]
