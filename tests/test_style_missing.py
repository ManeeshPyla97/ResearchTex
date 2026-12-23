"""A bibliography style that is not installed is an error the build reports,
and a rebuild after it is installed runs BibTeX again.

BibTeX says it only in the `.blg`, so a paper asking for rsc.bst came back
with every citation undefined and nothing said why (22 December 2026).
And latexmk will not run a program that failed again until a file of the
project's changes, which a style installed into the TeX tree is not.
"""

import asyncio
import shutil

import pytest

from nexttex.compile import FAILED_RULE, CompileScheduler, Outcome, ProjectPaths

BLG = ("This is BibTeX, Version 0.99e (TeX Live 2026)\n"
       "The top-level auxiliary file: main.aux\n"
       "I couldn't open style file rsc.bst\n---line 3 of file main.aux\n")
MAIN = ("\\documentclass{article}\n\\begin{document}\nSee \\cite{a}.\n"
        "\\bibliographystyle{rsc}\n\\bibliography{refs}\n\\end{document}\n")


def _scheduler(root):
    (root / "main.tex").write_text(MAIN, encoding="utf-8")
    paths = ProjectPaths(root=root, main=root / "main.tex", build_dir=root / "build")
    paths.build_dir.mkdir(exist_ok=True)
    return CompileScheduler(paths), paths


def _left(paths, aux="\\bibstyle{rsc}\n\\bibdata{refs}\n"):
    (paths.build_dir / "main.blg").write_text(BLG, encoding="utf-8")
    (paths.build_dir / "main.aux").write_text(aux, encoding="utf-8")
    paths.log.write_text("Output written on main.pdf (1 page, 9 bytes).\n", encoding="utf-8")


def test_a_style_bibtex_could_not_open_is_an_error_at_its_line(tmp_path):
    build, paths = _scheduler(tmp_path)
    _left(paths)
    (error,) = build._read_log().errors
    assert error.message == "BibTeX: I couldn't open style file rsc.bst"
    assert (error.file, error.line) == (paths.main, 4)


def test_a_style_the_document_no_longer_asks_for_is_not_reported(tmp_path):
    build, paths = _scheduler(tmp_path)
    _left(paths, aux="\\bibstyle{plain}\n\\bibdata{refs}\n")
    assert build._read_log().errors == []


@pytest.mark.parametrize("result,failed", [("2", True), ("0", False)])
def test_latexmks_database_says_whether_a_program_failed(result, failed):
    line = f'["bibtex b/m"] 1798003946.74623 "b/m.aux" "b/m.bbl" "b/m" 1798003946.76592 {result}\n'
    text = '# Fdb version 4\n' + line + '  "b/m.aux" 1798003946.74 97 0f3c "pdflatex"\n'
    assert bool(FAILED_RULE.search(text)) is failed


@pytest.mark.skipif(not shutil.which("latexmk") or not shutil.which("bibtex"),
                    reason="needs latexmk and bibtex")
@pytest.mark.parametrize("missing", ["bst", "sty"])
def test_a_rebuild_after_an_install_runs_what_failed_again(tmp_path, monkeypatch, missing):
    """The file arrives in a TeX tree outside the project, as tlmgr puts
    it, so nothing latexmk watches has changed."""
    home = tmp_path / "texmf"
    monkeypatch.setenv("TEXMFHOME", str(home))
    project = tmp_path / "paper"
    project.mkdir()
    build, paths = _scheduler(project)
    (project / "refs.bib").write_text("@misc{a, title={T}, year={2020}}\n", encoding="utf-8")
    if missing == "sty":
        paths.main.write_text(
            "\\documentclass{article}\n\\usepackage{zznothere}\n"
            "\\begin{document}x\\end{document}\n", encoding="utf-8")
        target = home / "tex" / "latex" / "zz" / "zznothere.sty"
        text = "\\ProvidesPackage{zznothere}\n"
    else:
        target = home / "bibtex" / "bst" / "zz" / "rsc.bst"
        text = ("ENTRY {title}{}{}\nFUNCTION {misc}{\"\\bibitem{\" cite$ * \"}\" * write$ "
                "newline$ title write$ newline$}\nREAD\nFUNCTION {begin}"
                "{\"\\begin{thebibliography}{1}\" write$ newline$}\nEXECUTE {begin}\n"
                "ITERATE {call.type$}\nFUNCTION {end}{\"\\end{thebibliography}\" write$ "
                "newline$}\nEXECUTE {end}\n")

    before = asyncio.run(build.build(force_full=True))
    assert before.outcome is Outcome.ERRORS
    target.parent.mkdir(parents=True)
    target.write_text(text, encoding="utf-8")
    after = asyncio.run(build.build(force_full=True))

    assert after.outcome is Outcome.OK, [e.message for e in after.log.errors]
    assert after.log.undefined_citations == []
