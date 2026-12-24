#!/usr/bin/env python3
"""Redraw the application's mark everywhere it has to be a file.

Run when the mark changes; the output is committed, so an ordinary checkout
and an ordinary install never need this or Pillow.

    scripts/make-icons.py

It writes:

    frontend/public/icon.png    512 px, for the Linux .desktop file
    frontend/public/favicon.ico 16 to 256, for the Windows shortcut
    docs/logo.svg               the mark the README shows

and prints the data URI that belongs in `frontend/index.html`, which cannot
reference a file because the favicon has to be right before any request for
one could be answered.

There is one mark, and it is drawn in two ways for one reason.

`frontend/src/Logo.tsx` draws it live and transparent, taking `--ink` and
`--pen` from whichever theme is on.  That is the right drawing wherever the
application's own stylesheet is present, and it is the original: everything
here is measured off it.

Everywhere else the mark has to survive on a ground nobody controls: a
browser's tab strip, a desktop wallpaper, a taskbar, GitHub in either of its
themes.  A transparent page outline in `--ink` is invisible on half of
those.  So those surfaces get the same geometry on the application's own
outermost ground, `--surround`, with the dark theme's ink and pen.  That is
one mark rendered for an opaque tile, not a second mark.

The mark is nine tenths the size it is in the live drawing, and everything
scales with it, because the live mark is drawn edge to edge in its own slot
and the interface around it supplies the air.  A tile has to supply its own.
Nine tenths was arrived at by rendering the live drawing beside candidates
and looking: it is the largest that still leaves a margin, and the smallest
whose page outline survives 16 px, where it lands at eight tenths of a pixel
and antialiases to a legible hairline.

The mark is a DNA double helix, drawn from the numbers below, and
`frontend/src/Logo.tsx` carries the same two strands as paths.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw
except ModuleNotFoundError:  # pragma: no cover - a developer-only script
    sys.exit("this needs Pillow: .venv/bin/python scripts/make-icons.py")

ROOT = Path(__file__).resolve().parent.parent

# The palette is the application's own, from frontend/src/styles.css.  A
# fixed brand violet was tried and is wrong: #7B45A0 measures 2.8:1 against
# the dark rail, under the 3:1 a graphic needs.
GROUND = "#1B1F1D"   # --surround, dark
INK = "#E3E8E2"      # --ink, dark
PEN = "#C988E7"      # --pen, dark

# Everything below is in the same 32 unit box as Logo.tsx, so the two can be
# compared by reading them side by side.
BOX = 32.0
TILE_RADIUS = 7.0    # the same corner the app draws on its own surfaces

# The mark is a DNA double helix: two strands that cross twice, joined by
# rungs, one strand in the ink and the other in the pen. It replaced a page
# struck through with a backslash, which a writer read as a slash in a box.
HELIX_CX = 16.0
HELIX_Y0, HELIX_Y1 = 3.4, 28.6
HELIX_AMP = 7.6
HELIX_TURNS = 1.5
STRAND_STROKE = 1.9
RUNG_STROKE = 1.2
RUNGS = 8
STEPS = 32


def strands() -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Both strands as polylines in box units."""
    first, second = [], []
    for i in range(STEPS + 1):
        t = i / STEPS
        y = HELIX_Y0 + t * (HELIX_Y1 - HELIX_Y0)
        dx = HELIX_AMP * math.sin(2 * math.pi * HELIX_TURNS * t)
        first.append((HELIX_CX + dx, y))
        second.append((HELIX_CX - dx, y))
    return first, second


def rungs() -> list[tuple[float, float, float]]:
    """(y, left x, right x) for each rung; none where the strands cross."""
    out = []
    for i in range(RUNGS):
        t = (i + 0.5) / RUNGS
        y = HELIX_Y0 + t * (HELIX_Y1 - HELIX_Y0)
        dx = HELIX_AMP * math.sin(2 * math.pi * HELIX_TURNS * t)
        if abs(dx) < 3.0:
            continue
        out.append((y, HELIX_CX - abs(dx), HELIX_CX + abs(dx)))
    return out


def path_d(points: list[tuple[float, float]]) -> str:
    head, *rest = points
    return f"M{head[0]:.2f} {head[1]:.2f}" + "".join(
        f" L{x:.2f} {y:.2f}" for x, y in rest
    )


def rung_d() -> str:
    return " ".join(f"M{l:.2f} {y:.2f} L{r:.2f} {y:.2f}" for y, l, r in rungs())


SUPERSAMPLE = 8
ICO_SIZES = (16, 32, 48, 64, 128, 256)


def draw(size: int) -> Image.Image:
    """The tile at `size` pixels, drawn large and reduced."""
    scale = size * SUPERSAMPLE / BOX
    px = size * SUPERSAMPLE
    image = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)

    def u(value: float) -> float:
        return value * scale

    pen.rounded_rectangle(
        (0, 0, px - 1, px - 1),
        radius=u(TILE_RADIUS),
        fill=GROUND,
    )

    def stroke(points, colour, weight):
        # Pillow has no round cap or join, so each stroke is a polyline
        # with a disc at every vertex.
        width = max(1, round(u(weight)))
        flat = [(u(x), u(y)) for x, y in points]
        pen.line(flat, fill=colour, width=width)
        r = width / 2
        for x, y in flat:
            pen.ellipse((x - r, y - r, x + r, y + r), fill=colour)

    for y, left, right in rungs():
        stroke([(left, y), (right, y)], INK, RUNG_STROKE)
    first, second = strands()
    stroke(first, INK, STRAND_STROKE)
    stroke(second, PEN, STRAND_STROKE)

    return image.resize((size, size), Image.LANCZOS)


def svg() -> str:
    """The same tile, as vector, for the README and for the tab."""
    first, second = strands()
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" '
        f'viewBox="0 0 32 32" role="img" aria-label="ResearchTex">'
        f"<title>ResearchTex</title>"
        f'<rect width="32" height="32" rx="{TILE_RADIUS:g}" fill="{GROUND}"/>'
        f'<path d="{rung_d()}" fill="none" stroke="{INK}" '
        f'stroke-width="{RUNG_STROKE:g}" stroke-linecap="round"/>'
        f'<path d="{path_d(first)}" fill="none" stroke="{INK}" '
        f'stroke-width="{STRAND_STROKE:g}" stroke-linecap="round" '
        f'stroke-linejoin="round"/>'
        f'<path d="{path_d(second)}" fill="none" stroke="{PEN}" '
        f'stroke-width="{STRAND_STROKE:g}" stroke-linecap="round" '
        f'stroke-linejoin="round"/>'
        f"</svg>"
    )


def data_uri(markup: str) -> str:
    """The favicon line for index.html.

    Only the characters that would confuse a URL are escaped, because an
    unescaped `#` truncates the document at the first colour and the failure
    is silent: the tab simply shows nothing. The markup keeps its double
    quotes and the attribute in `index.html` uses single ones, which is the
    only pairing that needs no escaping of either.
    """
    one_line = markup.replace('width="96" height="96" ', "")
    one_line = one_line.replace("<title>ResearchTex</title>", "")
    return one_line.replace("%", "%25").replace("#", "%23")


def main() -> None:
    public = ROOT / "frontend" / "public"
    public.mkdir(parents=True, exist_ok=True)

    png = public / "icon.png"
    draw(512).save(png)

    ico = public / "favicon.ico"
    largest = draw(max(ICO_SIZES))
    largest.save(ico, sizes=[(n, n) for n in ICO_SIZES])

    logo = ROOT / "docs" / "logo.svg"
    markup = svg()
    logo.write_text(markup + "\n", encoding="utf-8")

    for path in (png, ico, logo):
        print(f"  wrote {path.relative_to(ROOT)}")
    print()
    print("  frontend/index.html wants this, verbatim:")
    print(f"    <link rel=\"icon\" href='data:image/svg+xml,{data_uri(markup)}' />")


if __name__ == "__main__":
    main()
