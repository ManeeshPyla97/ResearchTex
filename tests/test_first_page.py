"""A project's first page is drawn once per build, for its tile.

`nexttex/first_page.py` finds the PDF without opening the project, draws
its first page with `pdftocairo` into the install's `pages/`, and serves
the same file until the PDF changes."""

import os
import shutil
import subprocess
import time

import pytest

from nexttex import first_page

HAS_TOOL = shutil.which("pdftocairo") is not None


def tiny_pdf(text: str = "Hello") -> bytes:
    """A one-page PDF with real offsets, small enough to write inline."""
    stream = f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "paper"
    (root / "build").mkdir(parents=True)
    (root / "main.tex").write_text("\\documentclass{article}\n")
    return root


@pytest.fixture
def home(tmp_path):
    first_page._REFUSED.clear()
    return tmp_path / "state"


@pytest.fixture
def calls(monkeypatch):
    """Every `pdftocairo` the module starts."""
    seen = []
    real = subprocess.run

    def counting(args, **kwargs):
        seen.append(args)
        return real(args, **kwargs)

    monkeypatch.setattr(first_page.subprocess, "run", counting)
    return seen


def test_nothing_built_says_so(project, home):
    assert first_page.picture(project, "p1", home) == (None, first_page.NOTHING_BUILT)
    shutil.rmtree(project / "build")
    assert first_page.picture(project, "p1", home) == (None, first_page.NOTHING_BUILT)


@pytest.mark.skipif(not HAS_TOOL, reason="pdftocairo is not installed")
def test_a_page_is_drawn_once_and_then_served(project, home, calls):
    (project / "build" / "main.pdf").write_bytes(tiny_pdf())
    picture, why = first_page.picture(project, "p1", home)
    assert why == "" and picture.is_file()
    assert picture.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    again, _ = first_page.picture(project, "p1", home)
    assert again == picture
    assert len(calls) == 1


@pytest.mark.skipif(not HAS_TOOL, reason="pdftocairo is not installed")
def test_a_new_build_draws_again_and_drops_the_old_picture(project, home, calls):
    pdf = project / "build" / "main.pdf"
    pdf.write_bytes(tiny_pdf("One"))
    old, _ = first_page.picture(project, "p1", home)
    pdf.write_bytes(tiny_pdf("Two, longer"))
    os.utime(pdf, ns=(time.time_ns(), time.time_ns() + 10**9))
    new, _ = first_page.picture(project, "p1", home)
    assert new != old and new.is_file() and not old.exists()
    assert len(calls) == 2


def test_the_kept_and_the_unfinished_pdf_are_not_the_page(project, home):
    (project / "build" / "main.kept.pdf").write_bytes(tiny_pdf())
    (project / "build" / "half.pdf").write_bytes(tiny_pdf()[:-20])
    assert first_page.pdf_for(project) is None


def test_the_preview_strips_first_document_wins(project, home):
    (project / "build" / "chapter.pdf").write_bytes(tiny_pdf())
    (project / "build" / "main.pdf").write_bytes(tiny_pdf())
    os.utime(project / "build" / "chapter.pdf", ns=(1, 1))
    (project / ".nexttex").mkdir()
    (project / ".nexttex" / "previews.json").write_text('["chapters/chapter.tex", "main.tex"]')
    assert first_page.pdf_for(project).name == "chapter.pdf"


def test_without_a_list_the_newest_finished_pdf_is_the_page(project, home):
    (project / "build" / "old.pdf").write_bytes(tiny_pdf())
    os.utime(project / "build" / "old.pdf", ns=(1, 1))
    (project / "build" / "main.pdf").write_bytes(tiny_pdf())
    assert first_page.pdf_for(project).name == "main.pdf"


def test_without_pdftocairo_the_reason_is_its_own(project, home, monkeypatch):
    (project / "build" / "main.pdf").write_bytes(tiny_pdf())
    monkeypatch.setattr(first_page.shutil, "which", lambda name: None)
    assert first_page.picture(project, "p1", home) == (None, first_page.NO_TOOL)


@pytest.mark.skipif(not HAS_TOOL, reason="pdftocairo is not installed")
def test_a_pdf_pdftocairo_refuses_is_tried_once(project, home, calls):
    (project / "build" / "main.pdf").write_bytes(b"%PDF-1.4\nnot a pdf at all\n%%EOF\n")
    assert first_page.picture(project, "p1", home) == (None, first_page.NOT_DRAWN)
    assert first_page.picture(project, "p1", home) == (None, first_page.NOT_DRAWN)
    assert len(calls) == 1
    assert not list(first_page.pages_dir(home).glob("*.png"))


@pytest.mark.skipif(not HAS_TOOL, reason="pdftocairo is not installed")
def test_forgetting_a_project_deletes_its_picture(project, home):
    (project / "build" / "main.pdf").write_bytes(tiny_pdf())
    picture, _ = first_page.picture(project, "p1", home)
    first_page.forget("p1", home)
    assert not picture.exists()
