"""Mapping a missing file to its package, and installing it.

The stand-in for tlmgr is a fake `create_subprocess_exec`, as in
`test_plots.py`, fed with output copied from a real `tlmgr search
--file --global` on this machine rather than typed.
"""

import asyncio
import sys
import re

from pathlib import Path

import pytest

from nexttex import texpkg
from nexttex.explain import annotate, missing_file

SEARCH_MINTED = """\
tlmgr: package repository https://mirrors.rit.edu/CTAN/systems/texlive/tlnet (verified)
minted:
\ttexmf-dist/tex/latex/minted/minted.sty
tex4ht:
\ttexmf-dist/tex/generic/tex4ht/minted-sty-hooks.4ht
"""

SEARCH_DOC_FIRST = """\
tlmgr: package repository https://example.org/tlnet (verified)
somedoc:
\ttexmf-dist/doc/latex/somedoc/thing.sty
thing:
\ttexmf-dist/tex/latex/thing/thing.sty
"""


class Done:
    def __init__(self, code: int, output: bytes):
        self.returncode = code
        self._output = output

    async def communicate(self):
        return self._output, b""

    def kill(self):
        pass


def fake_tlmgr(monkeypatch, answers: dict[tuple[str, ...], tuple[int, str]]):
    """A tlmgr that answers by its argv tail, recording every call."""
    seen: list[list[str]] = []

    async def fake_exec(*argv, **_):
        seen.append(list(argv))
        for tail, (code, output) in answers.items():
            if tuple(argv[-len(tail):]) == tail:
                return Done(code, output.encode())
        return Done(1, "unexpected")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setenv("NEXTTEX_TLMGR", "/fake/tlmgr")
    monkeypatch.setattr(texpkg, "_KNOWN", {})
    return seen


# -- the search --------------------------------------------------------------

def test_the_package_is_the_one_whose_path_ends_in_the_file_under_a_tex_tree():
    assert texpkg.parse_search(SEARCH_MINTED, "minted.sty") == "minted"


def test_a_documentation_tree_does_not_win_over_the_package_itself():
    assert texpkg.parse_search(SEARCH_DOC_FIRST, "thing.sty") == "thing"


def test_nothing_answers_for_a_file_no_package_provides():
    assert texpkg.parse_search("tlmgr: package repository x (verified)\n", "nothere.sty") == ""


def test_the_search_is_one_call_and_its_answer_is_remembered(monkeypatch):
    seen = fake_tlmgr(monkeypatch, {("search", "--file", "--global", "/minted.sty"): (0, SEARCH_MINTED)})
    first = asyncio.run(texpkg.package_for_file("minted.sty"))
    second = asyncio.run(texpkg.package_for_file("minted.sty"))
    assert first == {"file": "minted.sty", "package": "minted", "manager": "tlmgr"}
    assert second == first
    assert len(seen) == 1, "the drawer re-renders on every build and must not ask the mirror each time"
    assert seen[0][0] == "/fake/tlmgr"


@pytest.mark.parametrize("bad", ["../x.sty", "a b.sty", "--help", "x.png", "x"])
def test_a_name_that_is_not_a_file_a_package_could_provide_is_not_searched(monkeypatch, bad):
    seen = fake_tlmgr(monkeypatch, {})
    assert asyncio.run(texpkg.package_for_file(bad)) == {"file": bad, "package": "", "manager": ""}
    assert seen == []


def test_a_search_that_fails_answers_nothing_rather_than_raising(monkeypatch):
    fake_tlmgr(monkeypatch, {("search", "--file", "--global", "/x.sty"): (1, "tlmgr: no repository")})
    assert asyncio.run(texpkg.package_for_file("x.sty"))["package"] == ""


def test_a_search_that_hangs_is_given_up_on(monkeypatch):
    class Never:
        returncode = None

        async def communicate(self):
            await asyncio.sleep(60)

        def kill(self):
            pass

    async def fake_exec(*argv, **_):
        return Never()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setenv("NEXTTEX_TLMGR", "/fake/tlmgr")
    monkeypatch.setattr(texpkg, "_KNOWN", {})
    monkeypatch.setattr(texpkg, "SEARCH_TIMEOUT", 0.05)
    assert asyncio.run(texpkg.package_for_file("x.sty"))["package"] == ""


def test_no_manager_means_no_button(monkeypatch):
    monkeypatch.delenv("NEXTTEX_TLMGR", raising=False)
    monkeypatch.setattr(texpkg.shutil, "which", lambda name, path=None: None)
    monkeypatch.setattr(texpkg, "_KNOWN", {})
    assert asyncio.run(texpkg.package_for_file("x.sty")) == {"file": "x.sty", "package": "", "manager": ""}


# -- the install ---------------------------------------------------------------

def test_an_install_runs_the_manager_with_the_package_and_nothing_else(monkeypatch):
    seen = fake_tlmgr(monkeypatch, {("install", "minted"): (0, "tlmgr: package log updated")})
    assert asyncio.run(texpkg.install("minted")) == {"ok": True, "err": ""}
    assert seen == [["/fake/tlmgr", "install", "minted"]]


@pytest.mark.parametrize("bad", ["--repository=http://evil", "a; rm -rf /", "../x", "a b", ""])
def test_anything_that_is_not_a_package_name_is_refused_before_the_manager_sees_it(monkeypatch, bad):
    seen = fake_tlmgr(monkeypatch, {})
    result = asyncio.run(texpkg.install(bad))
    assert result["ok"] is False and "not a package name" in result["err"]
    assert seen == []


def test_a_failing_install_returns_the_managers_own_words(monkeypatch):
    """A TinyTeX behind its mirror says "remote repository is newer than
    local", and the writer needs to read that rather than "failed"."""
    stale = (
        "tlmgr: Remote repository is newer than local (2025 < 2026)\n"
        "Cross release updates are only supported with\n"
        "  update-tlmgr-latest(.sh/.exe) --update\n"
    )
    fake_tlmgr(monkeypatch, {("install", "minted"): (1, stale)})
    result = asyncio.run(texpkg.install("minted"))
    assert result["ok"] is False
    assert "Remote repository is newer than local" in result["err"]


#: What a TinyTeX whose tlmgr is older than its repository answers, as a
#: fresh macOS install printed it on 26 October 2026.
SELF_UPDATE_FIRST = (
    "tlmgr itself needs to be updated.\n"
    "Please do this via either\n"
    "  tlmgr update --self\n"
    "tlmgr: Terminating; please see warning above!\n"
    "tlmgr: package repository https://tlnet.yihui.org (not verified: gpg unavailable)\n"
)


def _tlmgr_behind_its_repository(monkeypatch, self_update_code=0):
    """A tlmgr that refuses `install` until `update --self` has run."""
    seen: list[list[str]] = []
    state = {"updated": False}

    async def fake_exec(*argv, **_):
        seen.append(list(argv))
        if list(argv[1:]) == ["update", "--self"]:
            state["updated"] = self_update_code == 0
            return Done(self_update_code, b"tlmgr: no self-updates for tlmgr available")
        if state["updated"]:
            return Done(0, b"tlmgr: package log updated")
        return Done(1, SELF_UPDATE_FIRST.encode())

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setenv("NEXTTEX_TLMGR", "/fake/tlmgr")
    return seen


def test_a_tlmgr_that_must_update_itself_does_so_once_and_installs(monkeypatch):
    """TinyTeX's bundle lags the rolling repository, so its tlmgr can refuse
    every install until `tlmgr update --self` has run. The button runs it
    and tries again, rather than showing the writer a terminal command."""
    seen = _tlmgr_behind_its_repository(monkeypatch)
    assert asyncio.run(texpkg.install("minted")) == {"ok": True, "err": ""}
    assert seen == [
        ["/fake/tlmgr", "install", "minted"],
        ["/fake/tlmgr", "update", "--self"],
        ["/fake/tlmgr", "install", "minted"],
    ]


def test_a_self_update_that_fails_is_reported_and_not_followed_by_an_install(monkeypatch):
    seen = _tlmgr_behind_its_repository(monkeypatch, self_update_code=1)
    result = asyncio.run(texpkg.install("minted"))
    assert result["ok"] is False
    assert [call[1:] for call in seen] == [["install", "minted"], ["update", "--self"]]


def test_a_cross_release_mirror_is_not_answered_with_a_self_update(monkeypatch):
    """`update --self` cannot cure "Remote repository is newer than local",
    so that failure is returned as it is."""
    stale = "tlmgr: Remote repository is newer than local (2025 < 2026)\n"
    seen = fake_tlmgr(monkeypatch, {("install", "minted"): (1, stale)})
    asyncio.run(texpkg.install("minted"))
    assert seen == [["/fake/tlmgr", "install", "minted"]]


def test_an_install_that_hangs_is_given_up_on(monkeypatch):
    class Never:
        returncode = None

        async def communicate(self):
            await asyncio.sleep(60)

        def kill(self):
            pass

    async def fake_exec(*argv, **_):
        return Never()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setenv("NEXTTEX_TLMGR", "/fake/tlmgr")
    monkeypatch.setattr(texpkg, "INSTALL_TIMEOUT", 0.05)
    result = asyncio.run(texpkg.install("minted"))
    assert result["ok"] is False and "five minutes" in result["err"]


# -- the row's name for the file ----------------------------------------------

@pytest.mark.parametrize("message,expected", [
    ("! LaTeX Error: File `mhchem.sty' not found.", "mhchem.sty"),
    ("! LaTeX Error: File `acmart.cls' not found.", "acmart.cls"),
    ("! LaTeX Error: File `t1phv.fd' not found.", "t1phv.fd"),
    ("! LaTeX Error: File `figures/plot.png' not found.", ""),
    ("! LaTeX Error: File `chapters/one.tex' not found.", ""),
    ("! Undefined control sequence.", ""),
    # The three from the papers joined on 22 December 2026, as TeX Live
    # 2026 words them; babel once ran its next sentence on to the line.
    ("BibTeX: I couldn't open style file rsc.bst", "rsc.bst"),
    ("Package biblatex Error: Style 'chem-acs' not found.", "chem-acs.bbx"),
    ("Package babel Error: Unknown option 'english'.", "english.ldf"),
    ("Package babel Error: Unknown option 'english'. Either you misspelled it", "english.ldf"),
    ("Package biblatex Error: Style '../x' not found.", ""),
])
def test_the_missing_file_is_named_only_when_a_package_could_provide_it(message, expected):
    assert missing_file(message) == expected


def test_the_row_carries_the_missing_file_beside_its_explanation():
    rows = annotate([
        {"severity": "error", "message": "! LaTeX Error: File `mhchem.sty' not found."},
        {"severity": "error", "message": "! Undefined control sequence."},
    ])
    assert rows[0]["missingFile"] == "mhchem.sty"
    assert rows[0]["explain"]["title"] == "A package that is not installed"
    assert "missingFile" not in rows[1]


# -- which TeX's manager ---------------------------------------------------------

def _bin(tmp_path, name: str, *tools: str):
    directory = tmp_path / name
    directory.mkdir()
    for tool in tools:
        path = directory / tool
        path.write_text("#!/bin/sh\n")
        path.chmod(0o755)
    return directory


def test_the_manager_is_the_one_beside_the_recorded_tex_not_the_first_on_path(tmp_path, monkeypatch):
    """The owner's laptop on 24 September 2026: MiKTeX chosen and
    recorded, TinyTeX still installed and first on PATH. The button must
    install into MiKTeX, with its current console, not into TinyTeX."""
    tinytex = _bin(tmp_path, "tinytex", "tlmgr", "pdflatex")
    miktex = _bin(tmp_path, "miktex", "miktex", "pdflatex")
    monkeypatch.delenv("NEXTTEX_TLMGR", raising=False)
    monkeypatch.delenv("NEXTTEX_TEX", raising=False)
    monkeypatch.setenv("PATH", f"{tinytex}:{miktex}")
    monkeypatch.setattr(texpkg.tools, "recorded_tex_dir", lambda: miktex)
    assert texpkg.manager_here() == ("miktex", str(miktex / "miktex"))


def test_with_nothing_recorded_the_manager_follows_the_engine(tmp_path, monkeypatch):
    miktex = _bin(tmp_path, "miktex", "mpm", "pdflatex")
    elsewhere = _bin(tmp_path, "elsewhere", "tlmgr")
    monkeypatch.delenv("NEXTTEX_TLMGR", raising=False)
    monkeypatch.delenv("NEXTTEX_TEX", raising=False)
    monkeypatch.setenv("PATH", f"{elsewhere}:{miktex}")
    monkeypatch.setattr(texpkg.tools, "recorded_tex_dir", lambda: None)
    assert texpkg.manager_here() == ("mpm", str(miktex / "mpm"))


def test_a_tex_with_no_manager_of_its_own_falls_back_to_path(tmp_path, monkeypatch):
    bare = _bin(tmp_path, "bare", "pdflatex")
    other = _bin(tmp_path, "other", "tlmgr")
    monkeypatch.delenv("NEXTTEX_TLMGR", raising=False)
    monkeypatch.delenv("NEXTTEX_TEX", raising=False)
    monkeypatch.setenv("PATH", f"{bare}:{other}")
    monkeypatch.setattr(texpkg.tools, "recorded_tex_dir", lambda: None)
    assert texpkg.manager_here() == ("tlmgr", str(other / "tlmgr"))


@pytest.mark.parametrize("kind,argv", [
    ("tlmgr", ["/t/tlmgr", "install", "lipsum"]),
    ("miktex", ["/t/tlmgr", "packages", "install", "lipsum"]),
    ("mpm", ["/t/tlmgr", "--install=lipsum"]),
])
def test_each_manager_is_asked_in_its_own_words(kind, argv):
    assert texpkg.install_argv(kind, "/t/tlmgr", "lipsum") == argv


def test_miktex_is_given_the_files_stem_without_a_search(monkeypatch):
    seen = fake_tlmgr(monkeypatch, {})
    monkeypatch.setattr(texpkg, "manager_here", lambda: ("miktex", "/m/miktex"))
    assert asyncio.run(texpkg.package_for_file("lipsum.sty")) == {
        "file": "lipsum.sty", "package": "lipsum", "manager": "miktex",
    }
    assert seen == []


def test_an_install_that_hangs_ends_its_whole_tree(monkeypatch):
    """`tlmgr.bat` is a shell running Perl; killing the shell alone left
    the Perl holding tlmgr's lock."""
    ended = []

    class Never:
        returncode = None
        pid = 4242

        async def communicate(self):
            await asyncio.sleep(60)

        def kill(self):
            pass

    async def fake_exec(*argv, **_):
        return Never()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(texpkg, "end_tree", lambda pid, hard=False: ended.append((pid, hard)))
    monkeypatch.setenv("NEXTTEX_TLMGR", "/fake/tlmgr")
    monkeypatch.setattr(texpkg, "INSTALL_TIMEOUT", 0.05)
    assert asyncio.run(texpkg.install("minted"))["ok"] is False
    assert ended == [(4242, True)]


def test_the_advice_names_both_distributions_managers():
    rows = annotate([{"severity": "error", "message": "! LaTeX Error: File `lipsum.sty' not found."}])
    fix = rows[0]["explain"]["fix"]
    assert "tlmgr install" in fix and "miktex packages install" in fix
    assert "For TinyTeX that is" not in fix


@pytest.mark.parametrize("kind,argv", [
    ("tlmgr", ["/t/tlmgr", "install", "parskip", "microtype"]),
    ("miktex", ["/t/tlmgr", "packages", "install", "parskip", "microtype"]),
    ("mpm", ["/t/tlmgr", "--install=parskip", "--install=microtype"]),
])
def test_a_list_is_one_command_in_each_managers_words(kind, argv):
    assert texpkg.install_argv(kind, "/t/tlmgr", ["parskip", "microtype"]) == argv


def test_a_templates_list_is_one_run_and_one_self_update(monkeypatch):
    """The OUP template's seventeen packages were seventeen tlmgr runs, and
    each could have asked for its own self-update."""
    seen = _tlmgr_behind_its_repository(monkeypatch)
    assert asyncio.run(texpkg.install(["parskip", "microtype", "siunitx"])) == {
        "ok": True, "err": ""}
    assert seen == [
        ["/fake/tlmgr", "install", "parskip", "microtype", "siunitx"],
        ["/fake/tlmgr", "update", "--self"],
        ["/fake/tlmgr", "install", "parskip", "microtype", "siunitx"],
    ]


def test_a_list_with_one_bad_name_installs_nothing(monkeypatch):
    seen = _tlmgr_behind_its_repository(monkeypatch)
    result = asyncio.run(texpkg.install(["parskip", "--location=evil"]))
    assert result["ok"] is False and seen == []
    assert asyncio.run(texpkg.install([]))["ok"] is False


def _miktex_that_has(monkeypatch, installed: set[str]):
    """A `miktex packages install` that refuses the whole list over the
    first package it already has, as MiKTeX 25.12 did on the owner's
    laptop on 29 October 2026, and otherwise installs them all."""
    seen: list[list[str]] = []

    async def fake_exec(*argv, **_):
        seen.append(list(argv))
        for name in argv[3:]:
            if name in installed:
                return Done(1, f"Sorry, but: {name}: package is already installed\n".encode())
        installed.update(argv[3:])
        return Done(0, b"")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(texpkg, "manager_here", lambda: ("miktex", "/m/miktex"))
    return seen


def test_a_miktex_list_with_installed_packages_installs_the_rest(monkeypatch):
    have = {"everyshi", "caption"}
    seen = _miktex_that_has(monkeypatch, have)
    result = asyncio.run(texpkg.install(["xstring", "everyshi", "caption", "cmap"]))
    assert result == {"ok": True, "err": ""}
    assert seen == [
        ["/m/miktex", "packages", "install", "xstring", "everyshi", "caption", "cmap"],
        ["/m/miktex", "packages", "install", "xstring", "caption", "cmap"],
        ["/m/miktex", "packages", "install", "xstring", "cmap"],
    ]
    assert {"xstring", "cmap"} <= have


def test_a_miktex_list_that_is_all_installed_is_done(monkeypatch):
    seen = _miktex_that_has(monkeypatch, {"everyshi", "caption"})
    assert asyncio.run(texpkg.install(["everyshi", "caption"])) == {"ok": True, "err": ""}
    assert len(seen) == 2


def test_another_miktex_failure_is_reported_as_it_was(monkeypatch):
    async def fake_exec(*argv, **_):
        return Done(1, b"Sorry, but: nosuch: unknown package\n")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(texpkg, "manager_here", lambda: ("miktex", "/m/miktex"))
    result = asyncio.run(texpkg.install(["nosuch", "cmap"]))
    assert result["ok"] is False and "unknown package" in result["err"]


def _miktex_lists(monkeypatch, listing: str):
    import subprocess

    class Done:
        returncode = 0
        stdout = listing

    monkeypatch.setattr(texpkg, "manager_here", lambda: ("miktex", "/m/miktex"))
    monkeypatch.setattr(texpkg, "_KNOWN", {})
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: Done())


def test_miktex_is_given_amscls_for_amsart(monkeypatch):
    """The laptop on 29 October 2026: amsart.cls offered "amsart", and
    MiKTeX answered "The requested package is unknown"."""
    _miktex_lists(monkeypatch, "amscls false\nxstring false\n")
    assert asyncio.run(texpkg.package_for_file("amsart.cls"))["package"] == "amscls"
    _miktex_lists(monkeypatch, "psnfss false\n")
    assert asyncio.run(texpkg.package_for_file("pifont.sty"))["package"] == "psnfss"


def test_a_stem_miktex_does_not_list_gets_no_button(monkeypatch):
    _miktex_lists(monkeypatch, "amscls false\nxstring false\n")
    assert asyncio.run(texpkg.package_for_file("pgfplots-nosuch.sty"))["package"] == ""
    assert asyncio.run(texpkg.package_for_file("xstring.sty"))["package"] == "xstring"


def test_miktex_finds_the_package_a_family_of_files_ships_in(monkeypatch):
    """The laptop on 13 November 2026: newtxtext.sty was said to come from
    no package, because MiKTeX ships it in newtx."""
    _miktex_lists(monkeypatch, "newtx false\nfontaxes false\n")
    assert asyncio.run(texpkg.package_for_file("newtxtext.sty"))["package"] == "newtx"
    # Not in the table: found as the longest start of the stem MiKTeX lists.
    _miktex_lists(monkeypatch, "fontaxes false\nfontawesome5 false\n")
    assert asyncio.run(texpkg.package_for_file("fontaxesextra.sty"))["package"] == "fontaxes"
    # Never shrunk below four letters.
    _miktex_lists(monkeypatch, "ae false\n")
    assert asyncio.run(texpkg.package_for_file("aenothing.sty"))["package"] == ""


# -- several files, several packages -------------------------------------------

SEARCH_THREE = """\
tlmgr: package repository https://mirror/tlnet (verified)
babel-english:
\ttexmf-dist/tex/generic/babel-english/english.ldf
biblatex-chem:
\ttexmf-dist/tex/latex/biblatex-chem/bbx/chem-acs.bbx
\ttexmf-dist/tex/latex/biblatex-chem/cbx/chem-acs.cbx
rsc:
\ttexmf-dist/bibtex/bst/rsc/rsc.bst
"""


@pytest.mark.skipif(sys.platform == "win32", reason="cmd.exe reads the bars as pipes")
def test_several_files_are_one_search(monkeypatch):
    monkeypatch.setattr(texpkg, "_KNOWN", {})
    files = ["rsc.bst", "chem-acs.bbx", "english.ldf", "nowhere.sty"]
    seen = fake_tlmgr(monkeypatch, {(texpkg.search_pattern(files),): (0, SEARCH_THREE)})
    found = asyncio.run(texpkg.packages_for_files([*files, "../x.sty"]))
    assert found == {"rsc.bst": "rsc", "chem-acs.bbx": "biblatex-chem",
                     "english.ldf": "babel-english", "nowhere.sty": ""}
    assert len(seen) == 1
    pattern = seen[0][-1]
    assert re.search(pattern, "texmf-dist/bibtex/bst/rsc/rsc.bst")
    assert not re.search(pattern, "texmf-dist/bibtex/bst/rsc/rscxbst")


def test_a_style_that_is_only_a_citation_style_is_found():
    output = "biblatex-x:\n\ttexmf-dist/tex/latex/biblatex-x/only.cbx\n"
    assert texpkg.found_in(output, "only.bbx") == "biblatex-x"


def test_miktex_finds_languages_and_biblatex_styles_by_their_family():
    known = {"babel-english", "biblatex", "biblatex-chem", "rsc"}
    assert texpkg.miktex_package("english.ldf", known) == "babel-english"
    assert texpkg.miktex_package("chem-acs.bbx", known) == "biblatex-chem"
    assert texpkg.miktex_package("rsc.bst", known) == "rsc"
    assert texpkg.miktex_package("klingon.ldf", known) == ""
    assert texpkg.miktex_package("odd.bbx", known) == ""


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a script")
def test_one_unknown_name_does_not_hide_that_the_rest_went_in(monkeypatch, tmp_path):
    fake = Path(__file__).resolve().parent / "fake_tlmgr.py"
    monkeypatch.setenv("NEXTTEX_TLMGR", str(fake))
    monkeypatch.setenv("NEXTTEX_FAKE_TLMGR_LOG", str(tmp_path / "log"))
    result = asyncio.run(texpkg.install(["rsc", "unknown-pkg", "textcase"]))
    assert result == {
        "ok": False, "failed": ["unknown-pkg"],
        "err": "tlmgr install: package unknown-pkg not present in repository.",
    }


def test_a_run_that_failed_with_every_package_in_is_a_success(monkeypatch):
    fake_tlmgr(monkeypatch, {("install", "rsc", "textcase"): (1, "a hook failed\n"),
                             ("--data", "name"): (0, "rsc\ntextcase\n")})
    assert asyncio.run(texpkg.install(["rsc", "textcase"])) == {"ok": True, "err": ""}


def test_a_run_that_installed_nothing_keeps_the_managers_words(monkeypatch):
    fake_tlmgr(monkeypatch, {("install", "rsc", "textcase"): (1, "Remote repository is newer than local\n"),
                             ("--data", "name"): (0, "latexmk\n")})
    assert asyncio.run(texpkg.install(["rsc", "textcase"])) == {
        "ok": False, "err": "Remote repository is newer than local"}
