"""Draw the PixMeld owl logo: a vector owl with aperture eyes and pixel-art wings.

python scripts/logo.py docs/images/pixmeld-logo.svg [--tile | --name]

--name puts the PixMeld name, in pixel letters, to the right of the owl.
"""

import math
import sys

BG = "#191426"
HEAD = "#5A3F8C"
CHEST = "#77589F"
CHEVRON = "#9C80C4"
DISC = "#F4E6D4"
DISC_IN = "#E9D3BE"
DARK = "#140F1E"
BEAK = "#F9B574"
BEAK_SHADE = "#E3955F"
BLADES = ["#F9B574", "#EE8A5C", "#F9C98E", "#E36A57", "#F7A766", "#EE8A5C"]
# Wing bands from the shoulder edge to the feather tips: (light, shade)
BANDS = [
    ("#9A7BD0", "#7E61B4"),
    ("#6B4C9A", "#573D83"),
    ("#B9477A", "#963A65"),
    ("#E36A57", "#C2554A"),
    ("#F9B574", "#E3955F"),
]
CX = 512
CELL = 20


def catmull(points, closed=False, n=14):
    pts = list(points)
    ext = [pts[-1]] + pts + [pts[0], pts[1]] if closed else [pts[0]] + pts + [pts[-1]]
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for k in range(n):
            t = k / n
            out.append(
                tuple(
                    0.5
                    * (
                        2 * p1[j]
                        + (-p0[j] + p2[j]) * t
                        + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t * t
                        + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t**3
                    )
                    for j in (0, 1)
                )
            )
    if not closed:
        out.append(pts[-1])
    return out


def arc(cx, cy, r, a0, a1, n=24):
    return [
        (
            cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
            cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)),
        )
        for i in range(n + 1)
    ]


def mirror(pts):
    return [(2 * CX - x, y) for x, y in pts][::-1]


def fmt(pts):
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)


def poly(pts, fill):
    return f'<polygon points="{fmt(pts)}" fill="{fill}"/>'


def circle(cx, cy, r, fill):
    return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{fill}"/>'


def chevron(x, y, color):
    return (
        f'<polyline points="{fmt([(x - 14, y), (x, y + 12), (x + 14, y)])}" fill="none" stroke="{color}" '
        'stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
    )


def iris(cx, cy, R, r0, rot):
    """Six-blade camera aperture."""
    parts = [circle(cx, cy, R + 12, DARK)]
    v = [
        (
            cx + r0 * math.cos(math.radians(rot + 60 * i)),
            cy + r0 * math.sin(math.radians(rot + 60 * i)),
        )
        for i in range(6)
    ]
    hits = []
    for i in range(6):
        a, b = v[i], v[(i + 1) % 6]
        dx, dy = b[0] - a[0], b[1] - a[1]
        fx, fy = b[0] - cx, b[1] - cy
        qa, qb, qc = (
            dx * dx + dy * dy,
            2 * (fx * dx + fy * dy),
            fx * fx + fy * fy - R * R,
        )
        t = (-qb + math.sqrt(qb * qb - 4 * qa * qc)) / (2 * qa)
        hits.append((b[0] + dx * t, b[1] + dy * t))
    for i in range(6):
        p0, p1 = hits[i], hits[(i + 1) % 6]
        a0 = math.degrees(math.atan2(p0[1] - cy, p0[0] - cx))
        a1 = math.degrees(math.atan2(p1[1] - cy, p1[0] - cx))
        while a1 < a0:
            a1 += 360
        parts.append(
            poly(
                [v[(i + 1) % 6]] + arc(cx, cy, R, a0, a1) + [v[(i + 2) % 6]], BLADES[i]
            )
        )
    parts.append(poly(v, DARK))
    parts.append(circle(cx - R * 0.38, cy - R * 0.42, R * 0.13, "#FFF6E8"))
    return parts


def owl_outline():
    tuft = (316, 188)
    left = catmull([(512, 302), (452, 292), (392, 268), tuft])[:-1] + catmull(
        [
            tuft,
            (330, 262),
            (312, 330),
            (298, 430),
            (300, 530),
            (318, 640),
            (356, 735),
            (420, 805),
            (512, 840),
        ]
    )
    return left + mirror(left)[1:-1]


def wing_cells():
    """Left wing folded down the side of the body, as {(x, y): colour} pixel cells.

    Drawn like a sprite: each row is a span of columns, following the body's edge
    and bulging out a little toward the bottom, where the long feathers end in
    stepped tips beside the talons. Feather rows run in colour bands that slope
    down toward the chest, each ending in a zigzag of darker tips.
    """
    x0, y0 = 282, 460  # on the same 20-unit grid as the talons
    spans = [
        (0, 6),
        (0, 6),
        (0, 6),
        (0, 6),  # shoulder, mostly behind the facial disc
        (1, 6),
        (1, 6),
        (1, 6),
        (1, 6),
        (1, 6),
        (1, 6),
        (2, 6),
        (2, 6),
        (2, 6),
        (3, 6),
        (3, 6),
        (4, 6),
        (4, 6),
        (5, 7),
        (5, 7),
        (6, 7),
        (6, 6),  # feather tips, beside the talons
    ]
    # lower edge of each colour band at the outer edge, in rows; bands slope inward
    band_ends = [4, 8, 12, 16]
    cells = {}
    for row, (first, last) in enumerate(spans):
        for col in range(first, last + 1):
            drop = col * 0.4 + (1 if col % 2 else 0)
            band = next((i for i, end in enumerate(band_ends) if row < end + drop), 4)
            light, shade = BANDS[band]
            edge = band < 4 and row + 1 >= band_ends[band] + drop
            tip = row == len(spans) - 1 or (
                row + 1 < len(spans)
                and not spans[row + 1][0] <= col <= spans[row + 1][1]
            )
            cells[(x0 + col * CELL, y0 + row * CELL)] = shade if edge or tip else light
    return cells


# Pixel letters, 7 rows tall: capitals and ascenders use every row, lowercase the bottom 5.
GLYPHS = {
    "P": ["#####.", "##..##", "##..##", "#####.", "##....", "##....", "##...."],
    "i": ["##", "..", "##", "##", "##", "##", "##"],
    "x": [".......", ".......", "##...##", ".##.##.", "..###..", ".##.##.", "##...##"],
    "M": ["##...##", "###.###", "#######", "##.#.##", "##...##", "##...##", "##...##"],
    "e": ["......", "......", ".####.", "##..##", "######", "##....", ".####."],
    "l": ["##.", "##.", "##.", "##.", "##.", "##.", ".##"],
    "d": ["....##", "....##", ".#####", "##..##", "##..##", "##..##", ".#####"],
}


def name_cells(text, x, y, cell):
    """Cream pixel letters with a dark outline and drop shadow, so they read on light
    and dark backgrounds; returns (rects, right edge)."""
    shadow, letters = [], []
    off, line_w = cell / 4, cell / 6
    for ch in text:
        glyph = GLYPHS[ch]
        for r, line in enumerate(glyph):
            for c, bit in enumerate(line):
                if bit == "#":
                    px, py = x + c * cell, y + r * cell
                    for dx, dy in ((-line_w, -line_w), (off - line_w, off - line_w)):
                        shadow.append(
                            f'<rect x="{px + dx:g}" y="{py + dy:g}" width="{cell + 2 * line_w:g}" height="{cell + 2 * line_w:g}" fill="{DARK}"/>'
                        )
                    letters.append(
                        f'<rect x="{px:g}" y="{py:g}" width="{cell}" height="{cell}" fill="{DISC}"/>'
                    )
        x += (len(glyph[0]) + 1) * cell
    return shadow + letters, x - cell + off + line_w


def build(tile=False, name=False):
    body = owl_outline()
    clip = f'<clipPath id="owl"><polygon points="{fmt(body)}"/></clipPath>'
    base = [poly(body, HEAD)]
    chest = catmull(
        [
            (430, 600),
            (512, 580),
            (594, 600),
            (602, 700),
            (566, 800),
            (512, 830),
            (458, 800),
            (422, 700),
        ],
        closed=True,
    )
    base.append(poly(chest, CHEST))
    for row, y in enumerate(range(640, 800, 34)):
        count = 3 if row % 2 == 0 else 2
        for j in range(count):
            base.append(chevron(CX + (j - (count - 1) / 2) * 50, y, CHEVRON))
    parts = [f'<g clip-path="url(#owl)">{"".join(base)}</g>']

    # Wings: pixel sprites resting on both sides of the body, mirrored
    cells = wing_cells()
    wing = []
    for (x, y), color in sorted(cells.items()):
        wing.append(
            f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" fill="{color}"/>'
        )
        wing.append(
            f'<rect x="{2 * CX - x - CELL}" y="{y}" width="{CELL}" height="{CELL}" fill="{color}"/>'
        )
    # retro pixel talons
    for x0 in (452, 532):
        for dx, dy in ((0, 0), (20, 0), (40, 0), (0, 20), (40, 20)):
            wing.append(
                f'<rect x="{x0 + dx - 10}" y="{824 + dy}" width="{CELL}" height="{CELL}" fill="{BEAK}"/>'
            )
    parts.append('<g shape-rendering="crispEdges">' + "".join(wing) + "</g>")

    # face on top: the facial disc overlaps the tops of the wings
    face = []
    for ex in (432, 592):
        face.append(circle(ex, 452, 122, DISC))
        face.append(circle(ex, 458, 100, DISC_IN))
    face += iris(432, 462, 74, 24, 14) + iris(592, 462, 74, 24, 46)
    beak = (
        catmull([(494, 494), (512, 486), (530, 494)])
        + catmull([(530, 494), (526, 540), (512, 578)])
        + catmull([(512, 578), (498, 540), (494, 494)])
    )
    face += [poly(beak, BEAK), poly([(512, 520), (526, 512), (512, 578)], BEAK_SHADE)]
    parts.append(f'<g clip-path="url(#owl)">{"".join(face)}</g>')

    xs = [x for x, _ in body] + [x for x, _ in cells]
    ys = [y for _, y in body] + [y + CELL for _, y in cells] + [864]
    minx, maxx, miny, maxy = min(xs), 2 * CX - min(xs), min(ys), max(ys)
    if name:
        cell = 42
        top = (miny + maxy) / 2 - 7 * cell / 2
        letters, maxx = name_cells("PixMeld", maxx + 2 * cell, top, cell)
        parts.append('<g shape-rendering="crispEdges">' + "".join(letters) + "</g>")
    pad = 16
    defs = f"<defs>{clip}</defs>"
    if tile:
        size = 1024
        s = 0.8 * size / max(maxx - minx, maxy - miny)
        tx, ty = size / 2 - s * (minx + maxx) / 2, size / 2 - s * (miny + maxy) / 2
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" role="img" aria-label="PixMeld">{defs}'
            f'<rect width="{size}" height="{size}" fill="{BG}"/><g transform="translate({tx:.1f} {ty:.1f}) scale({s:.4f})">'
            + "".join(parts)
            + "</g></svg>"
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{minx - pad:.0f} {miny - pad:.0f} {maxx - minx + 2 * pad:.0f} {maxy - miny + 2 * pad:.0f}" '
        f'role="img" aria-label="PixMeld">{defs}' + "".join(parts) + "</svg>"
    )


if __name__ == "__main__":
    with open(sys.argv[1], "w") as f:
        f.write(build(tile="--tile" in sys.argv, name="--name" in sys.argv))
