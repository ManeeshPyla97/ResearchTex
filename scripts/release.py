"""Decide the next version from what was merged, and write it down.

    python3 scripts/release.py plan     what a release now would be
    python3 scripts/release.py commit   make the version commit and its tag

Nobody picks a number. A commit that earns more than a fix says so in a
trailer on its message, `Release: feature` or `Release: breaking`, and this
takes the highest since the last tag. A change to the program with no
trailer is a fix; a push that touches only what `nexttex/updates.py` lists
as not the program releases nothing, so the number agrees with the update
footer. Threads that work at the same time therefore have nothing to agree
on, which they did not manage by hand: 4.55.3 was never tagged.

`.github/workflows/version.yml` runs `commit` on every push to master and
pushes the result. Standard library only, since it runs on a bare runner.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nexttex.updates import NOT_THE_PROGRAM  # noqa: E402
from nexttex.version import LINE, parse  # noqa: E402

FILE = "nexttex/version.py"
LEVELS = {"none": 0, "fix": 1, "feature": 2, "breaking": 3}
TRAILER = re.compile(r"^Release:[ \t]*(.*?)[ \t]*$", re.M | re.I)


class Problem(Exception):
    """Something a person has to put right, said in a sentence."""


def git(root: Path, *args: str) -> str:
    return subprocess.run(("git", *args), cwd=root, check=True, capture_output=True,
                          encoding="utf-8", errors="replace").stdout


def numbers(version: str) -> tuple:
    return tuple(int(part) for part in version.split("."))


def bumped(version: str, level: str) -> str:
    x, y, z = numbers(version)
    if level == "breaking":
        return f"{x + 1}.0.0"
    if level == "feature":
        return f"{x}.{y + 1}.0"
    return f"{x}.{y}.{z + 1}"


def is_program(path: str) -> bool:
    return path != FILE and not path.startswith(NOT_THE_PROGRAM)


def level_of(message: str, paths: list) -> str:
    """What one commit earns. A trailer wins, `none` included."""
    named = TRAILER.findall(message)
    if named:
        level = named[-1].lower()
        if level not in LEVELS:
            raise Problem(f"`Release: {named[-1]}` is not one of {', '.join(LEVELS)}")
        return level
    return "fix" if any(is_program(path) for path in paths) else "none"


def commits(root: Path, since: str) -> list:
    """(sha, subject, level) for each commit after `since`, oldest first."""
    found = []
    for sha in git(root, "rev-list", "--reverse", "--no-merges", f"{since}..HEAD").split():
        message = git(root, "log", "-1", "--format=%B", sha)
        paths = git(root, "show", "--format=", "--name-only", "-z", sha).split("\0")
        try:
            level = level_of(message, [path for path in paths if path])
        except Problem as problem:
            raise Problem(f"{sha[:8]}: {problem}") from None
        found.append((sha, message.splitlines()[0], level))
    return found


def plan(root: Path) -> dict:
    """What to do: `tag` a number the file already has, `bump`, or nothing."""
    tag = git(root, "tag", "--merged", "HEAD", "--list", "v*", "--sort=-v:refname").split()
    if not tag:
        raise Problem("no version tag is reachable from here; fetch the tags")
    last, filed = tag[0][1:], parse((root / FILE).read_text(encoding="utf-8"))
    if not filed:
        raise Problem(f"{FILE} has no VERSION line")
    if numbers(filed) > numbers(last):
        # Numbered by hand and never tagged: the tag is what is missing.
        sha = git(root, "log", "-1", "--format=%H", "-G", r"^VERSION = ", "--", FILE).strip()
        return {"do": "tag", "version": filed, "sha": sha, "last": last}
    since = commits(root, tag[0])
    level = max((entry[2] for entry in since), key=LEVELS.get, default="none")
    if level == "none":
        return {"do": "nothing", "version": last, "last": last}
    return {"do": "bump", "version": bumped(last, level), "level": level, "last": last,
            "because": [entry for entry in since if entry[2] == level]}


def carry_out(root: Path, planned: dict) -> None:
    version = planned["version"]
    target = planned.get("sha", "HEAD")
    if planned["do"] == "bump":
        path = root / FILE
        text = path.read_text(encoding="utf-8")
        path.write_text(LINE.sub(f'VERSION = "{version}"', text, count=1), encoding="utf-8")
        reasons = "\n".join(f"- {subject}" for _, subject, _ in planned["because"])
        git(root, "commit", "-q", "-m", f"ResearchTex is {version}", "-m",
            f"The highest level since {planned['last']} is {planned['level']}, earned by:\n\n{reasons}",
            "--", FILE)
    git(root, "tag", "-a", f"v{version}", "-m", f"ResearchTex {version}", target)


def main() -> int:
    parser = argparse.ArgumentParser(description="Decide the next version, and write it down.")
    parser.add_argument("action", choices=("plan", "commit"))
    action = parser.parse_args().action
    try:
        planned = plan(ROOT)
    except Problem as problem:
        print(f"release: {problem}", file=sys.stderr)
        return 1
    if planned["do"] == "nothing":
        print(f"Nothing to release: {planned['last']} stands.")
        return 0
    if planned["do"] == "tag":
        print(f"{planned['version']} is in the file and has no tag; {planned['sha'][:8]} gets it.")
    else:
        print(f"{planned['last']} becomes {planned['version']} ({planned['level']}):")
        for sha, subject, _ in planned["because"]:
            print(f"  {sha[:8]} {subject}")
    if action == "commit":
        carry_out(ROOT, planned)
    return 0


if __name__ == "__main__":
    sys.exit(main())
