"""The Figure studio's form, turned into a script and run for real."""

import ast
import asyncio
import importlib.util
from pathlib import Path

import pytest

from nexttex import figure_studio as studio
from nexttex import plots

needs_matplotlib = pytest.mark.skipif(
    importlib.util.find_spec("matplotlib") is None, reason="matplotlib is needed",
)

CSV = "t,signal,noise\n0,1.0,0.1\n1,2.0,0.2\n2,3.5,0.1\n3,5.0,0.3\n"


def data(tmp_path: Path, text: str = CSV, name: str = "data.csv") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def helper_names(variable: str) -> tuple:
    """The keys of PRESETS or PALETTES in figure_helper.py, read without
    importing it, since importing it would need matplotlib."""
    tree = ast.parse(Path("nexttex/figure_helper.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id == variable:
            return tuple(key.value for key in node.value.keys)
    raise AssertionError(variable)


def test_the_studio_offers_exactly_the_presets_and_palettes_the_helper_has():
    assert studio.PRESET_NAMES == helper_names("PRESETS")
    assert set(studio.PALETTE_NAMES) == set(helper_names("PALETTES"))


def test_the_header_and_first_rows_come_back_for_the_menus(tmp_path):
    answer = studio.columns(data(tmp_path))
    assert answer["columns"] == ["t", "signal", "noise"]
    assert answer["rows"][0] == ["0", "1.0", "0.1"]


def test_a_file_that_is_not_data_or_has_no_clean_header_is_refused(tmp_path):
    with pytest.raises(studio.StudioError, match="data file"):
        studio.columns(data(tmp_path, name="notes.md"))
    with pytest.raises(studio.StudioError, match="every column once"):
        studio.columns(data(tmp_path, "a,a\n1,2\n"))
    with pytest.raises(studio.StudioError, match="empty"):
        studio.columns(data(tmp_path, ""))


def test_every_bad_choice_is_named():
    cols = ["t", "signal"]
    good = {"x": "t", "y": ["signal"]}
    assert studio.check(good, cols)["preset"] == "article"
    for bad, word in [
        ({**good, "x": "nope"}, "horizontal"),
        ({**good, "y": []}, "between 1 and"),
        ({**good, "y": ["nope"]}, "not in the file"),
        ({**good, "kind": "pie"}, "kind of plot"),
        ({**good, "preset": "bad"}, "journal"),
        ({**good, "palette": "bad"}, "palette"),
        ({**good, "formats": ["exe"]}, "formats"),
        ({**good, "dpi": 7}, "resolution"),
        ({**good, "name": "../x"}, "name"),
        ({**good, "xlabel": "a\nb"}, "xlabel"),
    ]:
        with pytest.raises(studio.StudioError, match=word):
            studio.check(bad, cols)


def test_a_hostile_column_name_is_only_ever_a_string_in_the_script():
    nasty = 'x"); import os; os.system("true'
    choice = studio.check({"x": nasty, "y": [nasty]}, [nasty])
    source = studio.render("data.csv", choice)
    tree = ast.parse(source)
    calls = [
        node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
    ]
    assert "system" not in calls
    assert not any(
        isinstance(node, (ast.Import, ast.ImportFrom))
        and any(alias.name == "os" for alias in getattr(node, "names", []))
        for node in ast.walk(tree)
    )


@needs_matplotlib
@pytest.mark.parametrize("kind", ["line", "scatter", "bar"])
def test_each_kind_draws_and_saves_every_format_asked_for(tmp_path, kind):
    root = tmp_path / "paper"
    root.mkdir()
    (root / "data.csv").write_text(CSV, encoding="utf-8")
    plots.ensure_baseline(root)
    choice = studio.check(
        {
            "kind": kind, "x": "t", "y": ["signal", "noise"], "preset": "acs",
            "width": "column", "palette": "vivid", "formats": ["pdf", "png"],
            "dpi": 300, "name": "demo", "panel": True,
        },
        ["t", "signal", "noise"],
    )
    path = root / studio.script_name("demo")
    path.write_text(studio.render("data.csv", choice), encoding="utf-8")
    result = asyncio.run(plots.run(root, tmp_path / "state", path))
    assert result["ok"], result
    assert (root / "figures" / "demo.pdf").read_bytes().startswith(b"%PDF")
    from PIL import Image

    with Image.open(root / "figures" / "demo.png") as png:
        assert png.size[0] == round(3.25 * 300)
