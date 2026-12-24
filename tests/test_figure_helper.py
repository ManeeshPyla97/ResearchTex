"""The figure helper every agent-drawn script imports, run for real.

Q-005: it had no test at all, and it loaded its style sheet at import time,
so a writer who renamed or deleted `scripts/plotstyle.mplstyle`, which is
handed to them as theirs, broke every figure script with a traceback that
did not say why. Q-044: a script with a plain `savefig('figures/x.pdf')`
failed on a project with no `figures/` yet.
"""

import asyncio
import importlib.util
from pathlib import Path

import pytest

from nexttex import plots

needs_matplotlib = pytest.mark.skipif(
    importlib.util.find_spec("matplotlib") is None, reason="matplotlib is needed",
)

DRAW = (
    "import figure\n"
    "fig, ax = figure.figure()\n"
    "ax.plot([0, 1], [0, 1])\n"
    "print('Saved', figure.save(fig, 'line'))\n"
)


def project(tmp_path: Path) -> Path:
    root = tmp_path / "paper"
    root.mkdir()
    plots.ensure_baseline(root)
    (root / "scripts" / "line.py").write_text(DRAW, encoding="utf-8")
    return root


def run(root: Path, tmp_path: Path, name: str = "line.py") -> dict:
    return asyncio.run(plots.run(root, tmp_path / "state", root / "scripts" / name))


@needs_matplotlib
def test_the_helper_draws_at_the_page_width_and_saves_a_pdf(tmp_path):
    root = project(tmp_path)
    result = run(root, tmp_path)
    assert result["ok"], result
    assert "Saved figures/line.pdf" in result["out"]
    assert (root / "figures" / "line.pdf").read_bytes().startswith(b"%PDF")


@needs_matplotlib
def test_a_missing_style_sheet_is_said_and_the_figure_is_still_drawn(tmp_path):
    root = project(tmp_path)
    (root / "scripts" / "plotstyle.mplstyle").unlink()
    result = run(root, tmp_path)
    assert result["ok"], result
    assert result["err"].splitlines()[0] == (
        "scripts/plotstyle.mplstyle is missing, so this figure uses matplotlib's own style."
    )
    assert (root / "figures" / "line.pdf").is_file()


def test_figures_is_there_before_a_script_runs(tmp_path):
    root = tmp_path / "paper"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "plain.py").write_text(
        "open('figures/square.pdf', 'w').write('not really a pdf')\n", encoding="utf-8",
    )
    result = run(root, tmp_path, "plain.py")
    assert result["ok"], result
    assert (root / "figures" / "square.pdf").is_file()


def script(root: Path, name: str, body: str) -> None:
    (root / "scripts" / name).write_text(body, encoding="utf-8")


@needs_matplotlib
def test_a_journal_preset_sets_the_width_it_prints_at(tmp_path):
    root = project(tmp_path)
    script(
        root,
        "preset.py",
        "import figure\n"
        "fig, ax = figure.figure('column', preset='acs')\n"
        "print('W', fig.get_size_inches()[0])\n"
        "fig2, ax2 = figure.figure('page', preset='nature')\n"
        "print('W', fig2.get_size_inches()[0])\n",
    )
    result = run(root, tmp_path, "preset.py")
    assert result["ok"], result
    assert result["out"].split() == ["W", "3.25", "W", "7.2"]


@needs_matplotlib
def test_an_unknown_preset_names_the_ones_that_exist(tmp_path):
    root = project(tmp_path)
    script(root, "bad.py", "import figure\nfigure.figure(preset='nope')\n")
    result = run(root, tmp_path, "bad.py")
    assert not result["ok"]
    assert "unknown journal preset 'nope'" in result["err"]
    assert "acs" in result["err"]


@needs_matplotlib
def test_save_writes_every_format_asked_for_at_the_dpi_asked_for(tmp_path):
    root = project(tmp_path)
    script(
        root,
        "both.py",
        "import figure\n"
        "fig, ax = figure.figure('column', preset='acs')\n"
        "ax.plot([0, 1], [0, 1])\n"
        "print(*figure.save(fig, 'both', formats=('pdf', 'png', 'svg'), dpi=300))\n",
    )
    result = run(root, tmp_path, "both.py")
    assert result["ok"], result
    assert result["out"].split() == [
        "figures/both.pdf", "figures/both.png", "figures/both.svg",
    ]
    from PIL import Image

    with Image.open(root / "figures" / "both.png") as png:
        assert png.size[0] == round(3.25 * 300)
        assert round(png.info["dpi"][0]) == 300
    assert (root / "figures" / "both.pdf").read_bytes().startswith(b"%PDF")
    assert b"<svg" in (root / "figures" / "both.svg").read_bytes()


@needs_matplotlib
def test_a_name_with_an_extension_still_means_that_one_format(tmp_path):
    root = project(tmp_path)
    script(
        root,
        "one.py",
        "import figure\n"
        "fig, ax = figure.figure()\n"
        "print(figure.save(fig, 'one.tiff'))\n",
    )
    result = run(root, tmp_path, "one.py")
    assert result["ok"], result
    assert result["out"].split() == ["figures/one.tiff"]
    assert (root / "figures" / "one.tiff").is_file()


@needs_matplotlib
def test_a_named_palette_replaces_the_colour_cycle(tmp_path):
    root = project(tmp_path)
    script(
        root,
        "pal.py",
        "import figure\n"
        "from matplotlib import rcParams\n"
        "print(len(figure.palette('vivid')))\n"
        "figure.use_palette('vivid')\n"
        "fig, ax = figure.figure()\n"
        "line, = ax.plot([0, 1])\n"
        "print(line.get_color())\n"
        "print(sorted(figure.PALETTES))\n",
    )
    result = run(root, tmp_path, "pal.py")
    assert result["ok"], result
    lines = result["out"].splitlines()
    assert lines[0] == "8"
    assert lines[1].lower() == "#4f46e5"
    assert "okabe_ito" in lines[2] and "vivid" in lines[2] and "olive" in lines[2]


@needs_matplotlib
def test_panel_letters_are_bold_and_in_order(tmp_path):
    root = project(tmp_path)
    script(
        root,
        "panels.py",
        "import figure\n"
        "fig, axes = figure.figure('page', ncols=3)\n"
        "figure.panel_labels(axes)\n"
        "for ax in axes:\n"
        "    t = ax.texts[0]\n"
        "    print(t.get_text(), t.get_fontweight())\n",
    )
    result = run(root, tmp_path, "panels.py")
    assert result["ok"], result
    assert result["out"].split() == ["a", "bold", "b", "bold", "c", "bold"]
