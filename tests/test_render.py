import io

import pytest
from PIL import Image, ImageCms, ImageDraw

from pixmeld.engine import BadImage, render
from pixmeld.recipe import Recipe


def blob(im, fmt="PNG", **kwargs):
    f = io.BytesIO()
    im.save(f, fmt, **kwargs)
    return f.getvalue()


def output(data, ops=None, fmt="png", bg=None):
    recipe = Recipe.model_validate({"operations": ops or [], "output": {"format": fmt}})
    return Image.open(io.BytesIO(render(data, recipe, bg)))


def test_exif_before_crop_and_metadata():
    im = Image.new("RGB", (50, 80), "red")
    exif = Image.Exif()
    exif[274] = 6
    data = blob(im, "JPEG", exif=exif)
    assert output(data).size == (80, 50)
    assert (
        output(
            data, [{"op": "crop", "x": 60, "y": 0, "width": 20, "height": 20}]
        ).getexif()
        == {}
    )
    assert output(data, [{"op": "resize", "width": 40, "height": 40}]).size == (40, 25)


def test_profile():
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    data = blob(Image.new("RGB", (10, 10), "#548976"), icc_profile=profile)
    assert output(data).getpixel((0, 0)) == (84, 137, 118, 255)


def test_logo_alpha_holes_and_padding():
    im = Image.new("RGB", (80, 60), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((15, 5, 45, 34), fill="black")
    d.rectangle((25, 15, 30, 20), fill="white")
    out = output(blob(im), [{"op": "logo.v1", "color": "#ff0000", "padding": 3}])
    assert out.size == (37, 36)
    assert out.getpixel((4, 4)) == (255, 0, 0, 255)
    assert out.getpixel((14, 14))[-1] == 0
    assert out.getpixel((0, 0))[-1] == 0


def test_portrait_background_and_mirror():
    im = Image.new("RGBA", (30, 40), "red")
    ImageDraw.Draw(im).rectangle((0, 0, 14, 39), fill="blue")
    layout = {
        "width": 100,
        "height": 80,
        "position": "bottom-right",
        "scale": 0.5,
        "background_asset": "background",
    }
    out = output(
        blob(im),
        [
            {
                "op": "portrait.v1",
                "flip_portrait": True,
                "cutout": {"method": "alpha"},
                "layout": layout,
            }
        ],
        bg=blob(Image.new("RGB", (8, 8), "lime")),
    )
    assert out.getpixel((0, 0)) == (0, 255, 0, 255)
    assert out.getpixel((75, 70)) == (255, 0, 0, 255)
    assert out.getpixel((95, 70)) == (0, 0, 255, 255)


def test_gif_timing_loop_and_frames():
    im = Image.new("RGB", (10, 10), "red")
    data = blob(
        im,
        "GIF",
        save_all=True,
        append_images=[Image.new("RGB", im.size, "blue")],
        loop=2,
        duration=[80, 160],
    )
    out = output(data, [{"op": "flip"}], "gif")
    assert out.n_frames == 2
    assert out.info["duration"] == 80 and out.info["loop"] == 2
    out.seek(1)
    assert out.info["duration"] == 160 and out.convert("RGB").getpixel((5, 5)) == (
        0,
        0,
        255,
    )


def test_pdf_only_first_page():
    import pymupdf

    with pymupdf.open() as doc:
        page = doc.new_page(width=80, height=50)
        page.draw_rect(page.rect, color=(1, 0, 0), fill=(1, 0, 0))
        doc.new_page(width=8000, height=8000)
        out = output(doc.tobytes())
    assert out.size == (160, 100) and out.getpixel((50, 50))[:3] == (255, 0, 0)


def test_transparent_jpeg_flatten_and_limits():
    im = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    assert output(blob(im), fmt="jpeg").getpixel((5, 5)) == (255, 255, 255)
    with pytest.raises(BadImage):
        output(blob(im), [{"op": "canvas", "width": 8192, "height": 8192}])
    with pytest.raises(BadImage):
        output(b"invalid")
