"""Copied into a project as scripts/figure.py the first time it plots.

Two functions and no more. Everything a paper figure needs decided is
decided once here, so the script the agent writes is the part worth having a
model write: read the data, plot it, label the axes.

Edit this file. It is in your project, it is yours, and nothing overwrites
it after the first time. The two numbers most worth changing are at the top.
"""

from pathlib import Path

import matplotlib

# Never a window. This runs in a subprocess with no display, and pyplot.show()
# would otherwise sit waiting for a GUI event loop that will never arrive.
matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402  (after the backend is set)

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
FIGURES = PROJECT / "figures"

# The width your document actually gives a figure, in inches.
#
# This is the number that matters, and the only one here that depends on
# your document rather than on good practice. The rule it exists to keep is
# simple and is what makes a figure look like it belongs: draw it at the
# width it will be printed at, include it at \linewidth with no scaling, and
# the 9 pt labels in plotstyle.mplstyle are 9 pt on the page, the same size
# as the caption under them.
#
# Both mistakes are easy and both look wrong in the same way. Drawing at
# matplotlib's default 6.4 inches and including it at 0.8\linewidth shrinks
# the labels to about 5 pt, which is why every default figure is unreadable.
# Drawing a 3.4 inch figure and including it at the full 6.5 inch text width
# of a one-column article magnifies them by nearly two, and the axis label
# ends up larger than the body text.
#
# So `\linewidth` decides which of these you want, and `\linewidth` means
# different things in different classes:
#
#   \documentclass{article}    one column, so \linewidth is the text
#                              width: use width="page", the default
#   \documentclass[twocolumn]  \linewidth is one column: use width="column"
#   a figure spanning both      figure* in a two-column class: width="page"
#
# 6.5 is a one-column article at the one inch margins ResearchTex's own template
# sets. 3.4 is roughly a column of a two-column journal page. To be exact
# rather than roughly right, put \showthe\textwidth in your preamble, build
# once, and read the value off the log: divide points by 72.27 for inches.
PAGE_INCHES = 6.5
COLUMN_INCHES = 3.4

#: The height as a fraction of the width, per width, because the right
#: proportion is not the same for both.
#:
#: 0.62 is the golden section and is right for a narrow column figure. A
#: figure at the full text width and that proportion is four inches tall,
#: which is a third of the page for one plot: wide figures want to be
#: proportionally shorter, and the data usually reads better for it.
#:
#: A panel of maps or a correlation matrix wants 1.0, and you pass that.
ASPECT = {"page": 0.45, "column": 0.62}
DEFAULT_ASPECT = 0.5

#: Where a journal's own author guide has been read, its column and page
#: widths in inches, so that a figure is drawn at the width it prints at.
#: These are the widths the publishers state for a single column and for the
#: full text width; check the current guide for yours before submitting,
#: since a publisher can change them. Pass preset="name" to figure(), or add
#: a line here for a journal that is not listed.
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

#: Dots per inch for a raster copy. Journals ask for 300 for colour and 600
#: for line art, and 600 is fine for both at these sizes.
DEFAULT_DPI = 600

#: Colour cycles, as hex strings. "okabe_ito" is the style sheet's own and is
#: safe for every kind of colour blindness. "vivid" is saturated and varied
#: for slides, posters and screens, and its first four are still distinct in
#: greyscale only by lightness, so give lines a marker or a dash as well.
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

#: Lettering, as matplotlib settings laid over plotstyle.mplstyle. "paper"
#: is the style sheet as it is. "pyla" is the lettering of the same papers
#: as the "pyla" colours: Times New Roman for the numbers, the axis labels
#: in bold, a little larger than the sheet's. "sans" is Helvetica or Arial,
#: which some journals ask for.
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

STYLE = HERE / "plotstyle.mplstyle"

# The style sheet is yours to edit, rename or delete. Gone, every figure
# script that imports this file failed at import with a traceback that
# did not say why; now it says so on the run's first line and draws with
# matplotlib's own style.
try:
    plt.style.use(str(STYLE))
except OSError:
    import sys

    print(
        f"{STYLE.relative_to(PROJECT).as_posix()} is missing, so this figure "
        "uses matplotlib's own style.",
        file=sys.stderr,
    )


def figure(width="page", aspect=None, preset=None, **kwargs):
    r"""A figure and its axes, at the width it will be printed at.

    `width` is "page", "column", or a number of inches. The default is the
    full text width, because that is what `\linewidth` gives in a
    one-column document and a one-column document is what
    `\documentclass{article}` and this app's own template produce. In a
    two-column class, pass width="column".

    `preset` names a journal in PRESETS, whose column and page widths then
    replace the two numbers above, e.g. figure("column", preset="acs").

    `aspect` is the height as a fraction of the width, and it defaults to
    something sensible for the width you asked for. Pass 1.0 for a matrix or
    a panel of maps.

    Extra arguments go to `plt.subplots`, so `figure(ncols=2)` gives two
    panels side by side that still add up to one text width.
    """
    widths = {"column": COLUMN_INCHES, "page": PAGE_INCHES}
    if preset is not None:
        if preset not in PRESETS:
            raise ValueError(
                f"unknown journal preset {preset!r}; the ones here are "
                + ", ".join(sorted(PRESETS))
            )
        widths = PRESETS[preset]
    inches = widths.get(width, width)
    inches = float(inches)
    if aspect is None:
        aspect = ASPECT.get(width, DEFAULT_ASPECT)
    rows = kwargs.get("nrows", 1)
    return plt.subplots(figsize=(inches, inches * float(aspect) * rows), **kwargs)


RASTER = (".png", ".jpg", ".jpeg", ".tif", ".tiff")
KNOWN = (".pdf", ".svg", ".eps") + RASTER


def save(fig, name, formats=None, dpi=None):
    r"""Write the figure into the project's figures/ directory.

    With only a name, a PDF, as before: a figure in a paper is vector line
    work, and a PNG of it is resolution-locked the moment it is written. A
    name that ends in an extension (.png, .tiff, .svg, .eps) writes just that.

    `formats` writes several at once from one drawing, e.g.
    formats=("pdf", "png", "svg"): the vector copy for the paper and a raster
    for a slide or a journal's upload form. `dpi` is for the raster ones and
    defaults to DEFAULT_DPI.

    Returns the project-relative path, which is what \includegraphics
    wants, or a list of them when `formats` asked for more than one.
    """
    name = str(name)
    stem = Path(name).name
    if formats is None:
        suffix = Path(stem).suffix.lower()
        if suffix in KNOWN:
            stem = stem[: -len(suffix)]
            formats = (suffix[1:],)
        else:
            formats = ("pdf",)
    wanted = [f.lower().lstrip(".") for f in ([formats] if isinstance(formats, str) else formats)]
    for f in wanted:
        if f"." + f not in KNOWN:
            raise ValueError(f"cannot save a figure as .{f}")
    if stem.lower().endswith(KNOWN):
        stem = stem[: stem.rfind(".")]
    FIGURES.mkdir(parents=True, exist_ok=True)
    made = []
    for f in wanted:
        out = FIGURES / f"{stem}.{f}"
        if f"." + f in RASTER:
            fig.savefig(out, dpi=dpi or DEFAULT_DPI)
        else:
            fig.savefig(out)
        made.append(out.relative_to(PROJECT).as_posix())
    plt.close(fig)
    return made[0] if len(made) == 1 else made


def palette(name):
    """The colours of a named palette, as a list of hex strings."""
    if name not in PALETTES:
        raise ValueError(
            f"unknown palette {name!r}; the ones here are "
            + ", ".join(sorted(PALETTES))
        )
    return list(PALETTES[name])


def use_palette(name):
    """Make a named palette the colour cycle for the figures drawn after it."""
    plt.rcParams["axes.prop_cycle"] = matplotlib.cycler(color=palette(name))


def use_font(name):
    """Lay a named set of lettering from FONTS over the style sheet."""
    if name not in FONTS:
        raise ValueError(
            f"unknown font style {name!r}; the ones here are "
            + ", ".join(sorted(FONTS))
        )
    plt.rcParams.update(FONTS[name])


def panel_labels(axes, start="a", dx=-0.14, dy=1.04):
    """Bold panel letters, a, b, c, at the top left of each set of axes.

    Takes the axes figure() returned: one, a list, or a grid.
    """
    flat = list(getattr(axes, "flat", None) or ([axes] if not hasattr(axes, "__iter__") else axes))
    size = plt.rcParams["font.size"] + 1
    for k, ax in enumerate(flat):
        ax.text(
            dx, dy, chr(ord(start) + k), transform=ax.transAxes,
            fontsize=size, fontweight="bold", va="bottom", ha="right",
        )
