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


def helper_value(variable: str):
    """The literal value of PALETTES or FONTS in figure_helper.py."""
    tree = ast.parse(Path("nexttex/figure_helper.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id == variable:
            return ast.literal_eval(node.value)
    raise AssertionError(variable)


def test_the_studio_offers_exactly_the_presets_and_palettes_the_helper_has():
    assert studio.PRESET_NAMES == helper_names("PRESETS")
    assert set(studio.PALETTE_NAMES) == set(helper_names("PALETTES"))


def test_the_options_carry_every_choice_for_the_screen():
    options = studio.options()
    assert [p["name"] for p in options["palettes"]] == list(studio.PALETTE_NAMES)
    assert options["palettes"][0] == {"name": "ocean", "colours": studio.PALETTES["ocean"]}
    assert options["presets"]["aip"] == {"column": 3.37, "page": 6.69}
    assert options["fonts"] == list(studio.FONT_NAMES)
    assert options["dpis"] == list(studio.DPIS) and options["formats"] == list(studio.FORMATS)
    assert options["aspect"] == {"page": 0.45, "column": 0.62}
    assert "max_y" not in options


def test_the_studio_colours_and_fonts_are_the_helpers_own():
    # The script carries the colours and the fonts written out, so that a
    # project whose figure.py is older than a palette still draws with it;
    # the two copies are held equal here.
    assert studio.PALETTES == helper_value("PALETTES")
    assert studio.PRESETS == helper_value("PRESETS")
    assert studio.ASPECT == helper_value("ASPECT")
    assert studio.FONTS == helper_value("FONTS")


def test_ocean_and_gold_come_first_then_the_writers_own():
    assert studio.PALETTE_NAMES[:4] == ("ocean", "gold", "pyla", "pyla_marks")
    for name in ("okabe_ito", "vivid", "olive", "rose", "sunset"):
        assert name in studio.PALETTE_NAMES
    assert len(studio.PALETTE_NAMES) >= 12


def test_the_pyla_style_is_matplotlibs_ten_and_times_with_bold_labels():
    assert studio.PALETTES["pyla"][:4] == ["#1F77B4", "#FF7F0E", "#2CA02C", "#D62728"]
    assert len(studio.PALETTES["pyla"]) == 10
    assert studio.PALETTES["pyla_marks"] == ["#0000FF", "#FF0000", "#008000"]
    pyla = studio.FONTS["pyla"]
    assert pyla["font.serif"][0] == "Times New Roman"
    assert pyla["axes.labelweight"] == "bold"
    assert studio.FONTS["paper"] == {}


def test_every_palette_is_a_list_of_hex_colours():
    import re

    for name, colours in studio.PALETTES.items():
        assert len(colours) >= 3, name
        assert all(re.fullmatch(r"#[0-9A-F]{6}", c) for c in colours), name


def test_the_font_is_checked_and_defaults_to_the_style_sheet():
    cols = ["t", "signal"]
    assert studio.check({"x": "t", "y": ["signal"]}, cols)["font"] == "paper"
    assert studio.check({"x": "t", "y": ["signal"], "font": "pyla"}, cols)["font"] == "pyla"
    with pytest.raises(studio.StudioError, match="font"):
        studio.check({"x": "t", "y": ["signal"], "font": "comic"}, cols)


def test_the_script_writes_the_colours_out_rather_than_naming_them():
    choice = studio.check(
        {"x": "t", "y": ["signal"], "palette": "pyla", "font": "pyla"}, ["t", "signal"],
    )
    source = studio.render("data.csv", choice)
    ast.parse(source)
    assert "use_palette" not in source
    assert "'#1F77B4'" in source
    assert "'Times New Roman'" in source


def test_a_sample_of_rows_comes_back_for_the_sketch(tmp_path):
    rows = "".join(f"{k},{k * k}\n" for k in range(500))
    answer = studio.columns(data(tmp_path, "x,y\n" + rows))
    assert len(answer["rows"]) == studio.HEAD_ROWS
    assert len(answer["sample"]) == studio.SAMPLE_ROWS
    assert answer["sample"][3] == ["3", "9"]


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
        ({**good, "y": []}, "at least one column"),
        ({**good, "y": ["nope"]}, "not in the file"),
        ({**good, "kind": "pie"}, "kind of plot"),
        ({**good, "preset": "bad"}, "journal"),
        ({**good, "palette": "bad"}, "palette"),
        ({**good, "font": "bad"}, "font"),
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


@needs_matplotlib
def test_the_pyla_style_draws_in_its_own_colours(tmp_path):
    root = tmp_path / "paper"
    root.mkdir()
    (root / "data.csv").write_text(CSV, encoding="utf-8")
    plots.ensure_baseline(root)
    choice = studio.check(
        {"x": "t", "y": ["signal", "noise"], "palette": "pyla", "font": "pyla",
         "formats": ["png"], "dpi": 150, "name": "mine"},
        ["t", "signal", "noise"],
    )
    path = root / studio.script_name("mine")
    text = studio.render("data.csv", choice)
    text = text.replace("print('Saved'", "print(ax.lines[0].get_color(), ax.xaxis.label.get_fontweight())\nprint('Saved'")
    path.write_text(text, encoding="utf-8")
    result = asyncio.run(plots.run(root, tmp_path / "state", path))
    assert result["ok"], result
    first = result["out"].splitlines()[0].split()
    assert first[0].lower() == "#1f77b4"
    assert first[1] == "bold"


def test_the_width_is_written_out_so_an_older_helper_draws_a_new_journal():
    choice = studio.check({"x": "t", "y": ["signal"], "preset": "aip", "width": "page"}, ["t", "signal"])
    source = studio.render("data.csv", choice)
    assert "figure(6.69, aspect=0.45)" in source
    assert "preset=" not in source


def test_every_column_chosen_is_plotted_however_many():
    # A stabilization scan has a column per state, and ten or twenty states
    # is ordinary; the studio capped them at six.
    states = [f"State{k}" for k in range(1, 21)]
    choice = studio.check({"x": "Alpha", "y": states}, ["Alpha", *states])
    assert choice["y"] == states
    source = studio.render("ras.tsv", choice)
    assert repr(states) in source


def test_past_the_palettes_colours_the_lines_change_dash_rather_than_repeat():
    few = studio.check({"x": "t", "y": ["a", "b"], "palette": "ocean"}, ["t", "a", "b"])
    assert "linestyle=" not in studio.render("d.csv", few)
    states = [f"S{k}" for k in range(8)]
    many = studio.check({"x": "t", "y": states, "palette": "ocean"}, ["t", *states])
    assert "plt.cycler(linestyle=" in studio.render("d.csv", many)


@needs_matplotlib
def test_twelve_states_in_six_colours_draw_twelve_distinct_lines(tmp_path):
    root = tmp_path / "paper"
    root.mkdir()
    states = [f"State{k}" for k in range(1, 13)]
    rows = "\n".join(",".join([str(a)] + [str(a * k) for k in range(1, 13)]) for a in range(5))
    (root / "ras.csv").write_text("Alpha," + ",".join(states) + "\n" + rows + "\n", encoding="utf-8")
    plots.ensure_baseline(root)
    choice = studio.check(
        {"x": "Alpha", "y": states, "palette": "ocean", "formats": ["png"], "dpi": 150, "name": "many"},
        ["Alpha", *states],
    )
    path = root / studio.script_name("many")
    text = studio.render("ras.csv", choice).replace(
        "print('Saved'",
        "print(len(ax.lines), len({(l.get_color(), l.get_linestyle()) for l in ax.lines}))\nprint('Saved'",
    )
    path.write_text(text, encoding="utf-8")
    result = asyncio.run(plots.run(root, tmp_path / "state", path))
    assert result["ok"], result
    assert result["out"].splitlines()[0].split() == ["12", "12"]
