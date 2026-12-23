r"""What a project written on another computer needs that this TeX lacks.

A template says which packages it needs; a project that was joined or
opened from elsewhere does not, and LaTeX stops at the first file it cannot
find.  Six papers joined from one machine to another on 22 December 2026
needed about ninety packages, found one build at a time.  This reads the
sources for the files they name, asks the TeX which of those it has, and
the package manager which packages hold the rest.

It reads what is written, as `deps.py` does, and expands no macro.  A
package that loads another is not followed into the TeX tree: tlmgr brings
the ones it declares, and what is left is named by the next build, whose
missing files are handed in here too.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterable
from pathlib import Path

from . import texpkg, venues
from .deps import references, resolve, uncommented

_OPTIONS = r"\s*(?:\[(?P<options>[^\]]*)\]\s*)?\{(?P<names>[^}]*)\}"

#: Each command that names a file of the TeX's, and how the file is spelt.
LOADERS = (
    (re.compile(r"\\(?:documentclass|LoadClass(?:WithOptions)?)" + _OPTIONS), "{}.cls"),
    (re.compile(r"\\(?:usepackage|RequirePackage(?:WithOptions)?)" + _OPTIONS), "{}.sty"),
    (re.compile(r"\\usetheme" + _OPTIONS), "beamertheme{}.sty"),
    (re.compile(r"\\bibliographystyle" + _OPTIONS), "{}.bst"),
)

#: The options of biblatex that name a style.
BIBLATEX_STYLE = re.compile(r"(?:^|,)\s*(?:style|bibstyle|citestyle)\s*=\s*\{?([^,{}]+)")
#: A babel option that could be a language: a bare word, or main's value.
BABEL_LANGUAGE = re.compile(r"(?:^|,)\s*(?:main\s*=\s*)?([A-Za-z]+)\s*(?=,|$)")

#: How deep a chain of `\input` and house styles is followed.
MAX_FILES = 2000


def named_files(text: str) -> list[str]:
    """The TeX files a source asks for by name, in the order it does."""
    found: list[tuple[int, str]] = []
    for pattern, shape in LOADERS:
        for match in uncommented(pattern, text):
            names = [name.strip() for name in match.group("names").split(",")]
            files = [shape.format(name) for name in names if name]
            options = re.sub(r"(?m)(?<!\\)%.*$", "", match.group("options") or "")
            if "biblatex" in names:
                files += [f"{style.strip()}.bbx" for style in BIBLATEX_STYLE.findall(options)]
            if "babel" in names:
                files += [f"{language}.ldf" for language in BABEL_LANGUAGE.findall(options)]
            found += [(match.start(), file) for file in files]
    found.sort(key=lambda item: item[0])
    return [file for _, file in found if texpkg.MISSING_FILE.match(file)]


def wanted(root: Path, documents: Iterable[str]) -> list[str]:
    """The files these documents need from the TeX, each once.

    A file the project carries, a journal's class or a house style, is not
    asked for; it is read in its turn for what it loads.
    """
    root = root.resolve()
    queue = [root / name for name in documents]
    seen: set[Path] = set()
    out: dict[str, None] = {}
    while queue and len(seen) < MAX_FILES:
        path = queue.pop(0)
        if path in seen:
            continue
        seen.add(path)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for kind, reference in references(text):
            target = resolve(root, path, kind, reference) if kind in ("inc", "imp") else None
            if target is not None:
                queue.append(target)
        for file in named_files(text):
            own = next((base / file for base in (path.parent, root)
                        if (base / file).is_file()), None)
            if own is not None:
                queue.append(own.resolve())
            else:
                out.setdefault(file)
    return list(out)


def _lacking(files: list[str]) -> list[str]:
    """The files among these that the TeX does not have.

    Asked of kpsewhich, except on MiKTeX, whose kpsewhich opens an install
    window for a file it lacks (`texpkg.miktex_packages`); there the list of
    installed packages answers.
    """
    kind, path = texpkg.manager_here()
    if kind == "miktex":
        listed = texpkg.miktex_packages(path)
        if listed is None:
            return []
        have, known = listed
        return [file for file in files
                if (package := texpkg.miktex_package(file, known)) and package not in have]
    if kind != "tlmgr" or not files:
        return []
    # A biblatex style may be a citation style alone.
    here = venues._present([name for file in files for name in texpkg.searched_as(file)])
    if here is None:
        return []
    return [file for file in files if not here.intersection(texpkg.searched_as(file))]


async def needs(root: Path, documents: list[str], named: list[str]) -> dict:
    """`{"packages": [...], "manager": ...}`, in the order the sources ask for them.

    `named` is what the last builds said was missing, which the sources
    may not mention.  Fewer than two missing files is the drawer's
    ordinary one-package row, so the mirror is not asked about them here.
    """
    files = await asyncio.to_thread(wanted, root, documents)
    asked = list(dict.fromkeys([*named, *files]))
    lacking = await asyncio.to_thread(_lacking, asked)
    if len(lacking) < 2:
        return {"packages": [], "manager": ""}
    found = await texpkg.packages_for_files(lacking)
    packages = list(dict.fromkeys(name for name in found.values() if name))
    return {"packages": packages[:texpkg.MAX_AT_ONCE], "manager": texpkg.manager_here()[0]}
