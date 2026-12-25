"""The Figure studio: a form that becomes a figure script.

The studio does not draw anything itself. It turns a few choices (a data
file, which columns, a journal, a palette) into an ordinary Python script
that uses the project's own `scripts/figure.py`, and the writer's Run button
runs it. The script is the product: it lives in `scripts/`, it has a version
history, and a writer who outgrows the form opens it and carries on by hand.

Every value in the form is checked here before it is written into the
script, and the script is built from the checked values with `repr`, so a
column called `x"); import os; ...` is a column name and nothing more.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

#: Kept equal to PRESETS, PALETTES and FONTS in figure_helper.py by a test,
#: rather than imported, because that file imports matplotlib and this one
#: runs in the server, which need not have it. The script carries the
#: colours and the lettering written out rather than by name, so that a
#: project whose figure.py was copied before a palette existed still draws
#: with it. The order here is the order the studio's menu offers them in.
PRESETS = {
    "article": {"column": 3.4, "page": 6.5},
    "acs": {"column": 3.25, "page": 7.0},
    "rsc": {"column": 3.27, "page": 6.73},
    "nature": {"column": 3.5, "page": 7.2},
    "elsevier": {"column": 3.54, "page": 7.48},
    "aps": {"column": 3.4, "page": 7.0},
    "ieee": {"column": 3.5, "page": 7.16},
    "aip": {"column": 3.37, "page": 6.69},
}
PRESET_NAMES = tuple(PRESETS)
ASPECT = {"page": 0.45, "column": 0.62}
PALETTES = {
    "ocean": [
        "#03396C", "#0077B6", "#00A6A6", "#48CAE4", "#2A9D8F", "#8AB17D",
    ],
    "gold": [
        "#B8860B", "#1F4E79", "#8C2D19", "#2F6F4F", "#6A4C93", "#D9A300",
    ],
    # The colours of Maneesh Pyla's own papers, read off the figures of
    # "Exploring electronic resonances in pyridine" (J. Chem. Phys. 161,
    # 154306, 2024): its stabilization curves are matplotlib's ten, in
    # matplotlib's order, and its points and avoided crossings are the
    # primary blue, red and green.
    "pyla": [
        "#1F77B4", "#FF7F0E", "#2CA02C", "#D62728", "#9467BD", "#8C564B",
        "#E377C2", "#7F7F7F", "#BCBD22", "#17BECF",
    ],
    "pyla_marks": ["#0000FF", "#FF0000", "#008000"],
    "okabe_ito": [
        "#0072B2", "#D55E00", "#009E73", "#CC79A7", "#56B4E9", "#E69F00",
        "#000000",
    ],
    "vivid": [
        "#4F46E5", "#0EA5A4", "#D6336C", "#F59F00", "#2F9E44", "#339AF0",
        "#9C36B5", "#E8590C",
    ],
    "olive": [
        "#4B5D16", "#8F9E2A", "#D6A400", "#2F6F4F", "#8C4A2F", "#5B7DB1",
        "#6A4C93",
    ],
    "rose": [
        "#9B1D5A", "#D6336C", "#7A3E9D", "#2F6F8F", "#E08A00", "#4B5563",
    ],
    "sunset": [
        "#6A0572", "#C2185B", "#E64A19", "#F57C00", "#FBC02D", "#7B1FA2",
    ],
    "lagoon": [
        "#005F73", "#0A9396", "#94D2BD", "#EE9B00", "#CA6702", "#AE2012",
    ],
    "forest": [
        "#264027", "#3C6E47", "#87A96B", "#B5651D", "#6B4226", "#D4A373",
    ],
    "berry": [
        "#5F0F40", "#9A031E", "#E36414", "#FB8B24", "#0F4C5C", "#7B2CBF",
    ],
    "nordic": [
        "#2E3440", "#5E81AC", "#88C0D0", "#A3BE8C", "#EBCB8B", "#BF616A",
        "#B48EAD",
    ],
    "mono": ["#000000", "#404040", "#737373", "#A6A6A6"],
}
PALETTE_NAMES = tuple(PALETTES)
FONTS = {
    "paper": {},
    "pyla": {
        "font.family": "serif",
        "font.serif": [
            "Times New Roman", "Times", "Nimbus Roman", "STIXGeneral", "DejaVu Serif",
        ],
        "mathtext.fontset": "dejavusans",
        "axes.labelweight": "bold",
        "font.size": 11,
        "axes.labelsize": 12,
        "xtick.labelsize": 11,
        "ytick.labelsize": 11,
        "legend.fontsize": 9,
    },
    "sans": {
        "font.family": "sans-serif",
        "font.sans-serif": [
            "Helvetica", "Arial", "Liberation Sans", "Nimbus Sans", "DejaVu Sans",
        ],
        "mathtext.fontset": "dejavusans",
    },
}
FONT_NAMES = tuple(FONTS)
KINDS = ("line", "scatter", "bar")
WIDTHS = ("column", "page")
FORMATS = ("pdf", "png", "svg", "tiff")
DPIS = (150, 300, 600, 1200)

#: What a data file may be called, and how much of one is read to list its
#: columns: the header and a few rows, never the whole file.
DATA_SUFFIXES = (".csv", ".tsv", ".txt")
HEAD_ROWS = 5
#: How many rows the studio's sketch is drawn from, beside the menus.
SAMPLE_ROWS = 200
MAX_COLUMNS = 200
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")
LABEL_LIMIT = 80


def options() -> dict:
    """Every choice the studio's screen offers, in the order it offers them.

    The screen draws its swatches and its sketch from these, so the colours
    and the widths are written down here and in figure_helper.py only."""
    return {
        "presets": PRESETS,
        "aspect": ASPECT,
        "palettes": [{"name": name, "colours": PALETTES[name]} for name in PALETTE_NAMES],
        "fonts": list(FONT_NAMES),
        "kinds": list(KINDS),
        "widths": list(WIDTHS),
        "formats": list(FORMATS),
        "dpis": list(DPIS),
    }


class StudioError(ValueError):
    """A choice the form cannot turn into a script, said in plain words."""


def _delimiter(path: Path) -> str:
    return "\t" if path.suffix.lower() == ".tsv" else ","


def columns(path: Path) -> dict:
    """The header of a data file and its first rows, for the form's menus."""
    if path.suffix.lower() not in DATA_SUFFIXES or not path.is_file():
        raise StudioError("choose a .csv, .tsv or .txt data file in the project")
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle, delimiter=_delimiter(path))
            header = next(reader, None)
            if not header:
                raise StudioError("that file is empty")
            sample = []
            for row in reader:
                sample.append(row[: len(header)])
                if len(sample) >= SAMPLE_ROWS:
                    break
    except (OSError, UnicodeDecodeError, csv.Error):
        raise StudioError("that file cannot be read as text") from None
    names = [cell.strip() for cell in header][:MAX_COLUMNS]
    if len(set(names)) != len(names) or not all(names):
        raise StudioError("the first row must name every column once")
    return {"columns": names, "rows": sample[:HEAD_ROWS], "sample": sample}


def check(spec: dict, available: list[str]) -> dict:
    """The form's choices, validated and with the defaults filled in."""
    kind = spec.get("kind", "line")
    if kind not in KINDS:
        raise StudioError(f"the kind of plot must be one of {', '.join(KINDS)}")
    x = spec.get("x")
    y = spec.get("y")
    if not isinstance(x, str) or x not in available:
        raise StudioError("choose a column for the horizontal axis")
    # As many as the writer picks: a stabilization scan has a column per
    # state, and ten or twenty of them is ordinary. The file's own width,
    # MAX_COLUMNS, is the only bound.
    if not isinstance(y, list) or not y:
        raise StudioError("choose at least one column to plot")
    if not all(isinstance(item, str) and item in available for item in y):
        raise StudioError("a column to plot is not in the file")
    y = list(dict.fromkeys(y))
    preset = spec.get("preset") or "article"
    if preset not in PRESET_NAMES:
        raise StudioError(f"the journal must be one of {', '.join(PRESET_NAMES)}")
    width = spec.get("width", "column")
    if width not in WIDTHS:
        raise StudioError("the width must be column or page")
    palette = spec.get("palette", "okabe_ito")
    if palette not in PALETTE_NAMES:
        raise StudioError(f"the palette must be one of {', '.join(PALETTE_NAMES)}")
    font = spec.get("font", "paper")
    if font not in FONT_NAMES:
        raise StudioError(f"the font must be one of {', '.join(FONT_NAMES)}")
    formats = spec.get("formats") or ["pdf"]
    if (
        not isinstance(formats, list)
        or not formats
        or not all(item in FORMATS for item in formats)
    ):
        raise StudioError(f"the formats must come from {', '.join(FORMATS)}")
    formats = list(dict.fromkeys(formats))
    dpi = spec.get("dpi", 600)
    if dpi not in DPIS:
        raise StudioError(f"the resolution must be one of {', '.join(map(str, DPIS))}")
    name = spec.get("name") or "figure-1"
    if not isinstance(name, str) or not NAME.match(name):
        raise StudioError("the name may use letters, digits, dashes and underscores")
    labels = {}
    for key in ("xlabel", "ylabel"):
        text = spec.get(key, "")
        if not isinstance(text, str) or len(text) > LABEL_LIMIT or "\n" in text:
            raise StudioError(f"the {key} must be one short line")
        labels[key] = text
    return {
        "kind": kind, "x": x, "y": y, "preset": preset, "width": width,
        "palette": palette, "font": font, "formats": formats, "dpi": dpi, "name": name,
        "panel": bool(spec.get("panel", False)), **labels,
    }


#: The dashes a line takes once the palette's colours have each been used,
#: so the seventh of twenty states in a six-colour palette is the first
#: colour dashed rather than the first colour again.
DASHES = ["-", "--", ":", "-."]


def _cycle(colours: list[str], count: int, kind: str) -> list[str]:
    """The line that sets the colour cycle, with dashes past the colours."""
    cycle = f"plt.cycler(color={colours!r})"
    if count > len(colours) and kind == "line":
        cycle = f"plt.cycler(linestyle={DASHES!r}) * {cycle}"
    return [f"plt.rcParams['axes.prop_cycle'] = {cycle}"]


def script_name(name: str) -> str:
    """Where the script for a figure of this name lives, project-relative."""
    return f"scripts/studio_{name}.py"


def render(data: str, choice: dict) -> str:
    """The script for a checked choice, as text a writer can read and edit."""
    c = choice
    lines = [
        f'"""{c["name"]}: written by the Figure studio. Edit it freely; the',
        "studio only writes this file when you press Make figure again.",
        '"""',
        "",
        "import csv",
        "from pathlib import Path",
        "",
        "import matplotlib.pyplot as plt",
        "from figure import figure, save"
        + (", panel_labels" if c["panel"] else ""),
        "",
        f"DATA = Path(__file__).resolve().parent.parent / {data!r}",
        f"DELIMITER = {_delimiter(Path(data))!r}",
        f"X = {c['x']!r}",
        f"Y = {c['y']!r}",
        "",
        "",
        "def number(text):",
        "    try:",
        "        return float(text)",
        "    except ValueError:",
        "        return float('nan')",
        "",
        "",
        "with DATA.open(encoding='utf-8-sig', newline='') as handle:",
        "    rows = list(csv.DictReader(handle, delimiter=DELIMITER))",
        "",
        f"# The {c['palette']} colours and the {c['font']} lettering.",
        *_cycle(PALETTES[c["palette"]], len(c["y"]), c["kind"]),
        *([f"plt.rcParams.update({FONTS[c['font']]!r})"] if FONTS[c["font"]] else []),
        # The width is written out too, for the same reason as the colours:
        # a figure.py copied before a journal was added does not know it.
        f"# {c['preset']} {c['width']} width, {PRESETS[c['preset']][c['width']]} in.",
        f"fig, ax = figure({PRESETS[c['preset']][c['width']]!r}, "
        f"aspect={ASPECT[c['width']]!r})",
    ]
    if c["kind"] == "bar":
        lines += [
            "labels = [row[X] for row in rows]",
            "positions = list(range(len(rows)))",
            "slot = 0.8 / len(Y)",
            "for k, column in enumerate(Y):",
            "    ax.bar([p + k * slot - 0.4 + slot / 2 for p in positions],",
            "           [number(row[column]) for row in rows], slot, label=column)",
            "ax.set_xticks(positions)",
            "ax.set_xticklabels(labels, rotation=45, ha='right')",
        ]
    else:
        marker = "'o'" if c["kind"] == "scatter" else "None"
        style = "linestyle='none', " if c["kind"] == "scatter" else ""
        lines += [
            "xs = [number(row[X]) for row in rows]",
            "for column in Y:",
            f"    ax.plot(xs, [number(row[column]) for row in rows], {style}"
            f"marker={marker}, label=column)",
        ]
    lines += [
        f"ax.set_xlabel({(c['xlabel'] or c['x'])!r})",
        f"ax.set_ylabel({(c['ylabel'] or (c['y'][0] if len(c['y']) == 1 else ''))!r})",
    ]
    if len(c["y"]) > 1:
        lines.append("ax.legend()")
    if c["panel"]:
        lines.append("panel_labels(ax)")
    lines += [
        f"print('Saved', save(fig, {c['name']!r}, formats={tuple(c['formats'])!r}, "
        f"dpi={c['dpi']}))",
        "",
    ]
    return "\n".join(lines)
