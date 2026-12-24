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

#: Kept equal to PRESETS and PALETTES in figure_helper.py by a test, rather
#: than imported, because that file imports matplotlib and this one runs in
#: the server, which need not have it.
PRESET_NAMES = ("article", "acs", "rsc", "nature", "elsevier", "aps", "ieee")
PALETTE_NAMES = ("okabe_ito", "vivid", "olive", "gold", "rose", "ocean", "sunset")
KINDS = ("line", "scatter", "bar")
WIDTHS = ("column", "page")
FORMATS = ("pdf", "png", "svg", "tiff")
DPIS = (150, 300, 600, 1200)

#: What a data file may be called, and how much of one is read to list its
#: columns: the header and a few rows, never the whole file.
DATA_SUFFIXES = (".csv", ".tsv", ".txt")
HEAD_ROWS = 5
MAX_COLUMNS = 200
MAX_Y = 6
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$")
LABEL_LIMIT = 80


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
            rows = []
            for row in reader:
                rows.append(row[: len(header)])
                if len(rows) >= HEAD_ROWS:
                    break
    except (OSError, UnicodeDecodeError, csv.Error):
        raise StudioError("that file cannot be read as text") from None
    names = [cell.strip() for cell in header][:MAX_COLUMNS]
    if len(set(names)) != len(names) or not all(names):
        raise StudioError("the first row must name every column once")
    return {"columns": names, "rows": rows}


def check(spec: dict, available: list[str]) -> dict:
    """The form's choices, validated and with the defaults filled in."""
    kind = spec.get("kind", "line")
    if kind not in KINDS:
        raise StudioError(f"the kind of plot must be one of {', '.join(KINDS)}")
    x = spec.get("x")
    y = spec.get("y")
    if not isinstance(x, str) or x not in available:
        raise StudioError("choose a column for the horizontal axis")
    if not isinstance(y, list) or not 1 <= len(y) <= MAX_Y:
        raise StudioError(f"choose between 1 and {MAX_Y} columns to plot")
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
        "palette": palette, "formats": formats, "dpi": dpi, "name": name,
        "panel": bool(spec.get("panel", False)), **labels,
    }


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
        "from figure import figure, panel_labels, save, use_palette",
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
        f"use_palette({c['palette']!r})",
        f"fig, ax = figure({c['width']!r}, preset={c['preset']!r})",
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
