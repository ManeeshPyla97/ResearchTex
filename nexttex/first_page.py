"""A project's first page, small, for its tile on the projects screen.

The tile view shows each project as the top of its first page. The picture
is drawn from the project's last build by `pdftocairo`, from poppler, the
tool the equation, figure and export paths already use, and kept in the
install's own state directory, `pages/`, never in the writer's folder or
its `.nexttex/`. One file per project, named for the PDF it was drawn from
(`<id>-<mtime_ns>-<size>.png`), so an unchanged PDF is a lookup and a new
build draws again and deletes the old picture.

Finding the PDF must not open the project: the projects screen asks for
every tile at once, and opening one guesses its document by walking the
tree. So the PDF is the first document of `.nexttex/previews.json`, the
preview strip's own list, then the first document an older `nexttex.toml`
named, then the newest finished PDF in the build folder. A `.kept.pdf`,
the last build's pages waiting while the engine runs, is never the one,
and neither is a PDF a cancelled build left without its `%%EOF`.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path, PurePosixPath

from .compile import _finished_pdf
from .paths import state_home
from .project import STATE_DIR, ProjectConfig

#: How wide the picture is drawn, in pixels: twice a tile at its widest, so
#: it is sharp on a dense screen, and small enough to serve forty at once.
WIDTH = 480
#: Longer than any first page takes; a PDF that hangs `pdftocairo` must not
#: hold the projects screen.
TIMEOUT = 20

NOTHING_BUILT = "nothing built yet"
NO_TOOL = "pdftocairo is not on this machine"
NOT_DRAWN = "the page could not be drawn"

# A PDF `pdftocairo` refused, by the name its picture would have had, so a
# broken file is tried once per change and not once per visit.
_REFUSED: set[str] = set()


def pages_dir(home: Path | None = None) -> Path:
    return (home or state_home()) / "pages"


def _documents(root: Path) -> list[str]:
    try:
        listed = json.loads((root / STATE_DIR / "previews.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        listed = None
    names = [n for n in listed if isinstance(n, str)] if isinstance(listed, list) else []
    return names


def pdf_for(root: Path) -> Path | None:
    """The PDF a project's tile shows, or None when nothing is built."""
    try:
        config = ProjectConfig.load(root)
    except Exception:
        return None
    build = root / config.build_dir
    if not build.is_dir():
        return None
    for name in _documents(root) + list(config.inherited_documents):
        stem = PurePosixPath(name).stem
        candidate = build / f"{stem}.pdf"
        if stem and candidate.is_file() and _finished_pdf(candidate):
            return candidate
    newest: tuple[int, Path] | None = None
    for candidate in build.glob("*.pdf"):
        if candidate.name.endswith(".kept.pdf") or not candidate.is_file():
            continue
        try:
            when = candidate.stat().st_mtime_ns
        except OSError:
            continue
        if (newest is None or when > newest[0]) and _finished_pdf(candidate):
            newest = (when, candidate)
    return newest[1] if newest else None


def picture(root: Path, project_id: str, home: Path | None = None) -> tuple[Path | None, str]:
    """The picture of a project's first page and "", or None and why not.

    Blocking: it may run `pdftocairo`, so a route calls it in a thread."""
    pdf = pdf_for(root)
    if pdf is None:
        return None, NOTHING_BUILT
    try:
        stat = pdf.stat()
    except OSError:
        return None, NOTHING_BUILT
    folder = pages_dir(home)
    name = f"{project_id}-{stat.st_mtime_ns}-{stat.st_size}"
    target = folder / f"{name}.png"
    if target.is_file():
        return target, ""
    if name in _REFUSED:
        return None, NOT_DRAWN
    tool = shutil.which("pdftocairo")
    if tool is None:
        return None, NO_TOOL
    folder.mkdir(parents=True, exist_ok=True)
    # Drawn under a name of its own and moved into place, so a tile asking
    # while another request draws never reads half a PNG.
    drawing = folder / f".{name}.drawing"
    try:
        subprocess.run(
            [tool, "-png", "-singlefile", "-f", "1", "-l", "1",
             "-scale-to-x", str(WIDTH), "-scale-to-y", "-1", str(pdf), str(drawing)],
            check=True, capture_output=True, timeout=TIMEOUT,
        )
        Path(f"{drawing}.png").replace(target)
    except (OSError, subprocess.SubprocessError):
        Path(f"{drawing}.png").unlink(missing_ok=True)
        _REFUSED.add(name)
        return None, NOT_DRAWN
    forget(project_id, home, keep=target)
    return target, ""


def forget(project_id: str, home: Path | None = None, keep: Path | None = None) -> None:
    """Delete a project's pictures, but the one to keep."""
    folder = pages_dir(home)
    if not folder.is_dir():
        return
    for old in folder.glob(f"{project_id}-*.png"):
        if old != keep:
            old.unlink(missing_ok=True)
