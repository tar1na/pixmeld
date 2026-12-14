"""Build the operation explorer published on GitHub Pages from docs/explorer.

    python scripts/explorer.py           # writes docs/explorer/catalog.js
    python scripts/explorer.py --images  # also renders the example images (needs the models)
    python scripts/explorer.py --check   # fails if catalog.js is out of date

Each entry runs a real request through the engine. The samples, option tables and
version come from the recipe schema, so the page matches the code it ships with.
"""

import argparse
import io
import json
import sys
import tomllib
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pixmeld import recipe as recipe_models  # noqa: E402
from pixmeld.endpoints import TASKS  # noqa: E402
from pixmeld.recipe import Recipe  # noqa: E402

OUT = ROOT / "docs/explorer"
IMAGES = ROOT / "docs/images"
SERVER = "http://localhost:8000"

CATEGORIES = ["Cut out", "Size and shape", "Color and detail", "Layout", "Recipes"]

# Each entry: id, title, category, task (named endpoint or None), op, input image,
# options for the operation (without "op"), output settings, a summary and notes.
# "backdrop": "light" shows a dark transparent result on a light checkerboard.
# "input" names a file under docs/images or a generated input (see INPUTS).
ENTRIES = [
    {
        "id": "remove-background",
        "title": "Remove background",
        "category": "Cut out",
        "task": "remove-background",
        "op": "remove-background.v1",
        "input": "examples/product-before.jpg",
        "file": "product.jpg",
        "options": {},
        "summary": "Cut the main subject out of a photo with the fast AI model, close pinholes in the mask and crop to the largest subject.",
        "notes": [
            "Runs on the CPU and works offline once `pixmeld model fetch` has downloaded the model.",
            "Set `trim` to null to keep the full frame, or `cutout.close_radius` to 0 to keep every hole.",
            "For busy scenes set `cutout.precise` to true: SAM 2.1 redraws the object inside the model's box. It needs `pixmeld model fetch precise`.",
        ],
    },
    {
        "id": "cutout",
        "title": "Cutout",
        "category": "Cut out",
        "task": None,
        "op": "cutout",
        "input": "examples/product-before.jpg",
        "file": "product.jpg",
        "options": {"method": "ai", "model": "quality"},
        "summary": "The cutout step on its own: keep existing transparency, key out a solid background, or run an AI model, without cropping.",
        "notes": [
            "`auto` keeps existing transparency and otherwise keys out the corner color. `adaptive` also switches to AI when the border is busy.",
            "AI models: `fast` (U²-Net small), `quality` (full U²-Net), `portrait` (ormbg) and `portrait-fast` (MODNet). The portrait models only know people.",
            "Edges along an AI mask are re-estimated from the photo by default; set `refine_edges` to false to skip it.",
        ],
    },
    {
        "id": "portrait",
        "title": "Portrait",
        "category": "Cut out",
        "task": "portrait",
        "op": "portrait.v1",
        "input": "examples/portrait-before.jpg",
        "file": "portrait.jpg",
        "options": {
            "layout": {
                "width": 800,
                "height": 1000,
                "background": "#241b3b",
                "headroom": 0.08,
                "fill_below_headroom": True,
            }
        },
        "summary": "Cut a person out with the portrait model, trim them, and place them on a new canvas with headroom above the head.",
        "notes": [
            "`layout` takes every canvas option, including an uploaded background with blur and tint.",
            "`flip_portrait` mirrors the person, for example to face the center of a two-person layout.",
            "`clean_lower_edge` removes detached specks below the subject.",
        ],
    },
    {
        "id": "logo",
        "title": "Logo",
        "category": "Cut out",
        "task": "logo",
        "op": "logo.v1",
        "input": "demo/logo-flyer.jpg",
        "file": "logo.jpg",
        "options": {"padding": 12, "cutout": {"tolerance": 110}},
        "output": {"format": "png"},
        "backdrop": "light",
        "summary": "Turn a logo on a solid background into a transparent PNG: key out the corner color, trim, pad and optionally recolor.",
        "notes": [
            "Edge pixels take the logo's own color, so a logo cut from white has no pale outline on a dark page.",
            "Raise `cutout.tolerance` for photographed or scanned logos; the default 28 suits clean digital files.",
            "Set `color` to recolor the whole logo, for example white for dark pages.",
        ],
    },
    {
        "id": "close-mask",
        "title": "Close mask",
        "category": "Cut out",
        "task": "close-mask",
        "op": "close_mask",
        "input": "gen:pinholes",
        "file": "cutout.png",
        "options": {"radius": 2},
        "summary": "Close small holes and cracks in the transparency, keeping soft edges.",
        "notes": [
            "Grows the alpha channel by `radius` pixels and shrinks it back, so gaps narrower than about twice the radius close.",
            "Colors are untouched; only transparency changes.",
            "Logos with intentional holes, such as the inside of an O, keep them only if they are wider than the closing.",
        ],
    },
    {
        "id": "trim",
        "title": "Trim",
        "category": "Cut out",
        "task": "trim",
        "op": "trim",
        "input": "gen:framed-cutout",
        "file": "cutout.png",
        "options": {"region": "largest", "padding": 16},
        "summary": "Crop a transparent image to its visible pixels, then add a transparent border.",
        "notes": [
            "`largest` crops to the biggest connected shape and ignores stray specks.",
            "`margin` keeps source pixels around the box; `padding` then adds transparent pixels.",
        ],
    },
    {
        "id": "resize",
        "title": "Resize",
        "category": "Size and shape",
        "task": "resize",
        "op": "resize",
        "input": "examples/photo-before.jpg",
        "file": "photo.jpg",
        "options": {"width": 480},
        "output": {"format": "webp", "quality": 85},
        "summary": "Fit an image inside a width and height, cover them with a center crop, or stretch to them.",
        "notes": [
            "With one dimension the other follows the aspect ratio.",
            "`cover` and `stretch` need both dimensions.",
            "A JPEG that is only resized is decoded at a reduced scale first, which keeps large photos fast.",
        ],
    },
    {
        "id": "thumbnail",
        "title": "Thumbnail",
        "category": "Size and shape",
        "task": "thumbnail",
        "op": "resize",
        "input": "examples/photo-before.jpg",
        "file": "photo.jpg",
        "options": {"width": 160, "height": 120},
        "output": {"format": "jpeg", "quality": 85},
        "summary": "Shrink an image to fit a box, 150 × 150 by default. It never enlarges.",
        "notes": [
            "The thumbnail endpoint is resize with `fit: contain` and `shrink_only: true`.",
        ],
    },
    {
        "id": "crop",
        "title": "Crop",
        "category": "Size and shape",
        "task": "crop",
        "op": "crop",
        "input": "examples/photo-before.jpg",
        "file": "photo.jpg",
        "options": {"x": 470, "y": 150, "width": 420, "height": 300},
        "output": {"format": "jpeg", "quality": 90},
        "summary": "Cut a rectangle out of the image, measured from the top left after EXIF rotation.",
        "notes": ["A box that reaches past the image edge is rejected."],
    },
    {
        "id": "rotate",
        "title": "Rotate",
        "category": "Size and shape",
        "task": "rotate",
        "op": "rotate",
        "input": "examples/photo-before.jpg",
        "file": "photo.jpg",
        "options": {"degrees": 8},
        "summary": "Rotate counterclockwise by any angle. The canvas grows to fit and the new corners are transparent.",
        "notes": [
            "Set `expand` to false to keep the original frame and clip the corners."
        ],
    },
    {
        "id": "flip",
        "title": "Flip",
        "category": "Size and shape",
        "task": "flip",
        "op": "flip",
        "input": "examples/photo-before.jpg",
        "file": "photo.jpg",
        "options": {"axis": "horizontal"},
        "output": {"format": "jpeg", "quality": 90},
        "summary": "Mirror the image left to right, or top to bottom.",
        "notes": [],
    },
    {
        "id": "pad",
        "title": "Pad",
        "category": "Size and shape",
        "task": None,
        "op": "pad",
        "input": "gen:logo-cutout",
        "file": "logo.png",
        "options": {"pixels": 48},
        "backdrop": "light",
        "summary": "Add a transparent border of up to 256 pixels on every side.",
        "notes": ["Useful before a canvas or after a trim, to give a subject room."],
    },
    {
        "id": "adjust",
        "title": "Adjust",
        "category": "Color and detail",
        "task": "adjust",
        "op": "adjust",
        "input": "examples/photo-before.jpg",
        "file": "photo.jpg",
        "options": {"brightness": 1.1, "contrast": 1.15, "saturation": 1.25},
        "output": {"format": "jpeg", "quality": 90},
        "summary": "Change brightness, contrast, saturation and opacity.",
        "notes": [
            "1 leaves a setting unchanged. `lighten` adds a fraction of full brightness to every channel.",
        ],
    },
    {
        "id": "effect",
        "title": "Effect",
        "category": "Color and detail",
        "task": "effect",
        "op": "effect",
        "input": "examples/photo-before.jpg",
        "file": "photo.jpg",
        "options": {"kind": "grayscale"},
        "output": {"format": "jpeg", "quality": 90},
        "summary": "Apply one filter: grayscale, invert, blur, sharpen, autocontrast, denoise, edge outline or local contrast.",
        "notes": [
            "`radius` applies to blur and sharpen.",
            "`local_contrast` brings out detail in flat areas; `edge_preserving_denoise` smooths noise but keeps edges.",
        ],
    },
    {
        "id": "tint",
        "title": "Tint",
        "category": "Color and detail",
        "task": None,
        "op": "tint",
        "input": "gen:logo-cutout",
        "file": "logo.png",
        "options": {"color": "#f9b574"},
        "summary": "Recolor every visible pixel with one color, keeping the transparency and its soft edges.",
        "notes": [
            "Holes stay transparent. The logo task's `color` option uses this step."
        ],
    },
    {
        "id": "enhance",
        "title": "Enhance",
        "category": "Color and detail",
        "task": "enhance",
        "op": "enhance.v1",
        "input": "examples/denoise-before.jpg",
        "file": "photo.jpg",
        "options": {"style": "denoise"},
        "output": {"format": "jpeg", "quality": 92},
        "summary": "Preset clean-ups for photos: photo, detail, denoise or outline.",
        "notes": [
            "`photo` adds contrast, saturation and light sharpening.",
            "`detail` adds local contrast and sharpening.",
            "`denoise` smooths noise and restores local contrast; `outline` traces edges.",
        ],
    },
    {
        "id": "canvas",
        "title": "Canvas",
        "category": "Layout",
        "task": "canvas",
        "op": "canvas",
        "input": "gen:product-cutout",
        "file": "cutout.png",
        "options": {
            "width": 800,
            "height": 800,
            "background": "#f4e6d4",
            "scale": 0.8,
            "shadow": {"opacity": 0.25, "dx": 0, "dy": 14, "blur": 16},
        },
        "output": {"format": "webp", "quality": 90},
        "summary": "Place the subject on a sized canvas with a solid color or an uploaded background, and an optional shadow.",
        "notes": [
            "Width and height take pixels, `source` (the original's size) or `aspect` (follow the original's shape).",
            "Upload a background as the `background` file and set `background_asset` to `background`; it can be blurred, tinted or faded.",
            "`left-out` and `right-out` push a portrait partly off the edge, as on a speaker card.",
        ],
    },
    {
        "id": "product-listing",
        "title": "Product listing",
        "category": "Recipes",
        "task": None,
        "recipe": [
            {"op": "remove-background.v1"},
            {
                "op": "canvas",
                "width": 1000,
                "height": 1000,
                "background": "#ffffff",
                "scale": 0.8,
                "shadow": {"opacity": 0.2, "dx": 0, "dy": 10, "blur": 14},
            },
        ],
        "input": "examples/product-before.jpg",
        "file": "product.jpg",
        "output": {"format": "webp", "quality": 90},
        "summary": "Two steps in one request: cut out the product, then center it on a white square with a soft shadow.",
        "notes": [
            "The image is decoded once and encoded once, so nothing is compressed between steps.",
        ],
    },
    {
        "id": "speaker-card",
        "title": "Speaker card",
        "category": "Recipes",
        "task": None,
        "example": "examples/speaker-card.json",
        "input": "demo/speaker-studio.jpg",
        "background": "demo/backdrop.jpg",
        "file": "speaker.jpg",
        "summary": "A conference speaker card: portrait cutout, local contrast, then a blurred and tinted event backdrop with a shadow.",
        "notes": [
            "Send the backdrop as the `background` file. The same recipe gives every speaker the same framing.",
        ],
    },
    {
        "id": "sponsor-tile",
        "title": "Sponsor tile",
        "category": "Recipes",
        "task": None,
        "example": "examples/sponsor-dark.json",
        "input": "demo/logo-email.jpg",
        "file": "sponsor.jpg",
        "summary": "A sponsor logo recolored white and centered on a dark tile with a margin.",
        "notes": [
            "`examples/sponsor-light.json` makes the matching tile for light pages."
        ],
    },
]

# Field descriptions, keyed "Model.field" for a specific model or "field" for all.
FIELDS = {
    "Resize.width": "Target width in pixels.",
    "Resize.height": "Target height in pixels.",
    "shrink_only": "Never enlarge; images already inside the box keep their size.",
    "Resize.fit": "`contain` fits inside the box, `cover` fills it and crops the center, `stretch` ignores the aspect ratio.",
    "x": "Left edge of the box, in pixels from the left.",
    "y": "Top edge of the box, in pixels from the top.",
    "Crop.width": "Width of the box.",
    "Crop.height": "Height of the box.",
    "axis": "`horizontal` mirrors left to right, `vertical` top to bottom.",
    "expand": "Grow the canvas so nothing is clipped.",
    "degrees": "Counterclockwise angle.",
    "lighten": "Adds this fraction of full brightness to every channel; negative darkens.",
    "brightness": "Multiplier; 1 is unchanged.",
    "contrast": "Multiplier; 1 is unchanged.",
    "saturation": "Multiplier; 0 is gray, 1 is unchanged.",
    "opacity": "Multiplies the transparency; 1 is unchanged.",
    "kind": "The filter to apply.",
    "Effect.radius": "Blur or sharpen radius in pixels.",
    "method": "`auto` keeps existing transparency or keys the corner color, `chroma` keys a color, `ai` runs a model, `alpha` only reshapes existing transparency, `adaptive` picks alpha, chroma or AI from the image.",
    "Cutout.color": "Background color to key out; defaults to the median of the four corners.",
    "BackgroundCutout.color": "Background color to key out; defaults to the median of the four corners.",
    "model": "AI model: `fast`, `quality`, `portrait` (people) or `portrait-fast` (people).",
    "enhance_contrast": "Stretch the contrast of the copy the model sees; the output colors are unchanged.",
    "enhance_edges": "Sharpen the copy the model sees, for soft photos.",
    "refine_edges": "Re-estimate transparency along the AI mask's edge from the photo.",
    "precise": "Let SAM 2.1 redraw the object inside the model's box; drops clutter, takes a few seconds more.",
    "close_radius": "Close holes in the mask narrower than about twice this many pixels.",
    "shrink": "Erode the mask by this many pixels, to cut away a halo.",
    "black": "Mask level that becomes fully transparent.",
    "white": "Mask level that becomes fully opaque.",
    "supersample": "Work on a mask 2 or 3 times larger for smoother edges on small images.",
    "tolerance": "Color distance that counts as background for chroma keying.",
    "feather": "Blur the mask edge by this many pixels.",
    "pixels": "Transparent border on each side.",
    "CloseMask.radius": "Closing radius in pixels.",
    "region": "`all` crops to every visible pixel, `largest` to the biggest connected shape.",
    "trim_region": "`all` crops to every visible pixel, `largest` to the biggest connected shape.",
    "margin": "Pixels kept around the subject.",
    "Canvas.margin": "Space kept clear inside every edge of the canvas.",
    "clean_lower_edge": "Remove detached specks below the subject.",
    "padding": "Transparent border added after trimming.",
    "Tint.color": "The new color for every visible pixel.",
    "Logo.color": "Recolor the logo; leave empty to keep its colors.",
    "Logo.trim": "Crop to the logo; false keeps the full frame.",
    "Logo.cutout": "How the background is removed; keys the corner color by default.",
    "Shadow.color": "Shadow color.",
    "Shadow.opacity": "Shadow opacity.",
    "dx": "Horizontal offset in pixels.",
    "dy": "Vertical offset in pixels.",
    "blur": "Blur radius in pixels.",
    "spread": "Grow the shadow's shape before blurring.",
    "Canvas.width": "Pixels, `source` for the original's width, or `aspect` to follow the original's shape.",
    "Canvas.height": "Pixels, `source` for the original's height, or `aspect` to follow the original's shape.",
    "background": "Canvas color, with optional alpha as #rrggbbaa.",
    "background_asset": "Set to `background` to use the uploaded background file.",
    "position": "Where the subject sits; `left-out` and `right-out` push it partly off the edge.",
    "scale": "Subject height as a fraction of the canvas height.",
    "headroom": "Space above the subject as a fraction of the canvas height.",
    "fill_below_headroom": "Size the subject to fill everything below the headroom.",
    "shoulder_crop": "How far `left-out` and `right-out` push the subject off the edge, as a fraction of its width.",
    "background_fit": "How the background file fills the canvas.",
    "background_opacity": "Opacity of the background file.",
    "background_blur": "Blur radius for the background file.",
    "background_tint": "Color laid over the background file, with alpha.",
    "shadow": "true for a default drop shadow, or an object with its settings.",
    "Portrait.cutout": "How the person is cut out; the portrait AI model by default.",
    "layout": "Canvas settings for placing the person.",
    "flip_portrait": "Mirror the person before placing them.",
    "BackgroundRemoval.cutout": "Cutout settings; the fast AI model with one pixel of gap closing by default.",
    "BackgroundRemoval.trim": "Crop settings after the cutout; null keeps the full frame.",
    "style": "Preset: `photo`, `detail`, `denoise` or `outline`.",
    "format": "`png`, `jpeg`, `webp`, `gif`, or `auto` for JPEG when opaque and PNG when transparent.",
    "lossless": "Lossless WebP.",
    "quality": "JPEG and WebP quality, 1 to 100.",
}

OP_MODEL = {
    "resize": "Resize",
    "crop": "Crop",
    "flip": "Flip",
    "rotate": "Rotate",
    "adjust": "Adjust",
    "effect": "Effect",
    "cutout": "Cutout",
    "remove-background.v1": "BackgroundRemoval",
    "enhance.v1": "Enhance",
    "close_mask": "CloseMask",
    "pad": "Pad",
    "trim": "Trim",
    "tint": "Tint",
    "canvas": "Canvas",
    "portrait.v1": "Portrait",
    "logo.v1": "Logo",
}


def describe(defs, name, depth=0):
    """Rows for a model's fields, with nested models one level down."""
    rows = []
    for field, spec in defs[name].get("properties", {}).items():
        if field == "op":
            continue
        options = [s for s in spec.get("anyOf", [spec]) if s.get("type") != "null"]
        nested = next(
            (s["$ref"].rsplit("/", 1)[-1] for s in options if "$ref" in s), None
        )
        kinds = []
        for s in options:
            if "$ref" in s:
                kinds.append("object")
            elif "enum" in s or "const" in s:
                kinds.append(
                    " | ".join(
                        (
                            v if isinstance(v, str) else json.dumps(v)
                            for v in s.get("enum", [s.get("const")])
                        )
                    )
                )
            else:
                kinds.append(s.get("type", "any"))
        limits = [
            f"{label} {options[0][key]}"
            for key, label in (
                ("minimum", "≥"),
                ("exclusiveMinimum", ">"),
                ("maximum", "≤"),
            )
            if options and key in options[0]
        ]
        rows.append(
            {
                "name": field,
                "type": " or ".join(kinds)
                + (" or null" if len(options) < len(spec.get("anyOf", [spec])) else ""),
                "default": spec.get(
                    "default",
                    "required" if field in defs[name].get("required", []) else None,
                ),
                "limits": ", ".join(limits),
                "text": FIELDS.get(f"{name}.{field}", FIELDS.get(field, "")),
                "fields": describe(defs, nested, depth + 1)
                if nested and depth == 0
                else None,
                "model": nested,
            }
        )
    return rows


def operations(entry):
    if "example" in entry:
        return json.loads((ROOT / entry["example"]).read_text())["operations"]
    if "recipe" in entry:
        return entry["recipe"]
    step = {"op": entry["op"], **entry["options"]}
    if entry.get("task"):
        # Spell out what the task fixes beyond the operation's defaults, so the
        # recipe does the same as the task (thumbnail never enlarges).
        model = TASK_MODELS[entry["task"]]
        task = model.model_validate(entry["options"]).model_dump(mode="json")
        base = getattr(recipe_models, OP_MODEL[entry["op"]])
        plain = base.model_validate(entry["options"]).model_dump(mode="json")
        step |= {k: v for k, v in task.items() if plain.get(k) != v}
    return [step]


def output(entry):
    if "example" in entry:
        return json.loads((ROOT / entry["example"]).read_text())["output"]
    return entry.get("output", {"format": "png"})


def result_name(entry):
    ext = {"jpeg": "jpg", "auto": "png"}.get(
        output(entry)["format"], output(entry)["format"]
    )
    return f"{entry['id']}.{ext}"


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def samples(entry):
    recipe = {"version": 1, "operations": operations(entry), "output": output(entry)}
    out = result_name(entry)
    bg = "background.jpg" if entry.get("background") else None
    if entry.get("task"):
        path = f"/v1/images/{entry['task']}"
        fields = [f"-F file=@{entry['file']}"]
        if entry["options"]:
            fields.append(f"-F 'options={compact(entry['options'])}'")
        if "output" in entry:
            fields.append(f"-F 'output={compact(entry['output'])}'")
        data = {}
        if entry["options"]:
            data["options"] = entry["options"]
        if "output" in entry:
            data["output"] = entry["output"]
        tool = {"task": entry["task"], "input_path": entry["file"], "output_path": out}
        if entry["options"]:
            tool["options"] = entry["options"]
        if "output" in entry:
            tool["output"] = entry["output"]
        mcp = "run_task " + json.dumps(tool, indent=2, ensure_ascii=False)
    else:
        path = "/v1/render"
        fields = [f"-F file=@{entry['file']}", f"-F 'recipe={compact(recipe)}'"]
        data = {"recipe": recipe}
        tool = {"input_path": entry["file"], "output_path": out, "recipe": recipe}
        if bg:
            tool["background_path"] = bg
        mcp = "run_recipe " + json.dumps(tool, indent=2, ensure_ascii=False)
    if bg:
        fields.insert(1, f"-F background=@{bg}")
    curl = (
        f"curl --fail-with-body -sS {SERVER}{path} \\\n  "
        + " \\\n  ".join(fields)
        + f" \\\n  -o {out}"
    )
    files = f'"file": open("{entry["file"]}", "rb")'
    if bg:
        files += f', "background": open("{bg}", "rb")'
    lines = ",\n".join(f'        "{k}": json.dumps({v!r})' for k, v in data.items())
    python = (
        "import json\n\nimport requests\n\n"
        f'response = requests.post(\n    "{SERVER}{path}",\n'
        f"    files={{{files}}},\n"
        + (f"    data={{\n{lines},\n    }},\n" if data else "")
        + ")\nresponse.raise_for_status()\n"
        f'open("{out}", "wb").write(response.content)'
    )
    return {
        "path": path,
        "curl": curl,
        "python": python,
        "mcp": mcp,
        "recipe": json.dumps(recipe, indent=2, ensure_ascii=False),
    }


TASK_MODELS = {task.slug: task.options for task in TASKS}


def fields(defs, entry, ops):
    if len(ops) > 1:
        return None
    if not entry.get("task"):
        return describe(defs, OP_MODEL[ops[0]])
    # The task's own model, with its defaults; texts come from the operation's model.
    schema = TASK_MODELS[entry["task"]].model_json_schema()
    return describe({**defs, OP_MODEL[ops[0]]: schema}, OP_MODEL[ops[0]])


def catalog():
    defs = Recipe.model_json_schema()["$defs"]
    rendered_file = OUT / "img/rendered.json"
    rendered = (
        json.loads(rendered_file.read_text())
        if rendered_file.exists()
        else {"version": None, "sizes": {}}
    )
    entries = []
    for entry in ENTRIES:
        Recipe.model_validate(
            {"operations": operations(entry), "output": output(entry)}
        )
        ops = [step["op"] for step in operations(entry)]
        entries.append(
            {
                "id": entry["id"],
                "title": entry["title"],
                "category": entry["category"],
                "task": entry.get("task"),
                "ops": ops,
                "summary": entry["summary"],
                "notes": entry["notes"],
                "samples": samples(entry),
                "fields": fields(defs, entry, ops),
                "images": {
                    "before": f"img/{entry['id']}-before.webp",
                    "after": f"img/{entry['id']}-after.webp",
                },
                "sizes": rendered["sizes"].get(entry["id"]),
                "backdrop": entry.get("backdrop", "dark"),
            }
        )
    return {
        "version": tomllib.loads((ROOT / "pyproject.toml").read_text())["project"][
            "version"
        ],
        "rendered_with": rendered["version"],
        "categories": CATEGORIES,
        "entries": entries,
        "output": describe(defs, "Output"),
    }


def generated():
    data = json.dumps(catalog(), indent=1, ensure_ascii=False)
    return f"// Generated by scripts/explorer.py from the recipe schema. Do not edit.\nwindow.PIXMELD = {data};\n"


# Inputs made from other inputs, so chained examples start from a realistic file.
def make_input(name, render):
    if name == "pinholes":
        img = Image.new("RGBA", (640, 400), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((60, 60, 580, 340), 60, fill="#e36a57")
        draw.ellipse((250, 120, 390, 260), fill=(0, 0, 0, 0))
        for x in range(90, 560, 37):
            for y in range(90, 320, 29):
                if not 230 < x < 410 or not 100 < y < 280:
                    draw.ellipse((x, y, x + 3, y + 3), fill=(0, 0, 0, 0))
        for x in range(80, 560, 8):
            draw.line(
                (x, 200 + (x % 24) - 12, x + 6, 200 + (x % 24) - 12),
                fill=(0, 0, 0, 0),
                width=2,
            )
        return img
    if name == "framed-cutout":
        source = (IMAGES / "examples/product-before.jpg").read_bytes()
        return render(
            source, {"operations": [{"op": "remove-background.v1", "trim": None}]}
        )
    if name == "product-cutout":
        source = (IMAGES / "examples/product-before.jpg").read_bytes()
        return render(source, {"operations": [{"op": "remove-background.v1"}]})
    if name == "logo-cutout":
        source = (IMAGES / "demo/logo-flyer.jpg").read_bytes()
        return render(
            source,
            {
                "operations": [
                    {"op": "logo.v1", "padding": 12, "cutout": {"tolerance": 110}}
                ]
            },
        )
    raise KeyError(name)


def save(img, path, longest=720):
    img = img.copy()
    img.thumbnail((longest, longest), Image.Resampling.LANCZOS)
    img.save(path, "WEBP", quality=88, method=6)


def images():
    from pixmeld.engine import render as engine_render

    def render(data, recipe, background=None):
        out = engine_render(data, Recipe.model_validate(recipe), background)
        return Image.open(io.BytesIO(out)).convert("RGBA")

    folder = OUT / "img"
    folder.mkdir(exist_ok=True)
    sizes = {}
    for entry in ENTRIES:
        if entry["input"].startswith("gen:"):
            source = make_input(entry["input"][4:], render)
            buf = io.BytesIO()
            source.save(buf, "PNG")
            data = buf.getvalue()
        else:
            data = (IMAGES / entry["input"]).read_bytes()
            source = Image.open(io.BytesIO(data))
        background = (
            (IMAGES / entry["background"]).read_bytes()
            if entry.get("background")
            else None
        )
        result = render(
            data, {"operations": operations(entry), "output": output(entry)}, background
        )
        save(source.convert("RGBA"), folder / f"{entry['id']}-before.webp")
        save(result, folder / f"{entry['id']}-after.webp")
        sizes[entry["id"]] = [list(source.size), list(result.size)]
        print(entry["id"], source.size, "→", result.size, flush=True)
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    (folder / "rendered.json").write_text(
        json.dumps({"version": version, "sizes": sizes}, indent=1) + "\n"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--images", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = OUT / "catalog.js"
    if args.check:
        if path.read_text() != generated():
            sys.exit(
                "docs/explorer/catalog.js is out of date: run python scripts/explorer.py"
            )
        return
    path.write_text(generated())
    if args.images:
        images()


if __name__ == "__main__":
    main()
