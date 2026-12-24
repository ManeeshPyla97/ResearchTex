"""The version is worked out from what was merged, not picked."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("release_script", ROOT / "scripts" / "release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        return subprocess.run(("git", *args), cwd=tmp_path, check=True, text=True,
                              capture_output=True).stdout.strip()

    def commit(message, path="server/main.py"):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(target.read_text() + "x\n" if target.exists() else "x\n")
        git("add", "-A")
        git("commit", "-q", "-m", message)

    git("init", "-q", "-b", "master")
    for key, value in (("user.name", "t"), ("user.email", "t@example.com"),
                       ("commit.gpgsign", "false"), ("tag.gpgsign", "false")):
        git("config", key, value)
    (tmp_path / "nexttex").mkdir()
    (tmp_path / release.FILE).write_text('"""Doc."""\n\nVERSION = "1.2.3"\n')
    git("add", "-A")
    git("commit", "-q", "-m", "ResearchTex is 1.2.3")
    git("tag", "-a", "v1.2.3", "-m", "ResearchTex 1.2.3")
    return tmp_path, git, commit


def test_a_change_to_the_program_is_a_fix_unless_it_says_more(repo):
    root, _, commit = repo
    commit("The preview keeps its place")
    assert release.plan(root)["version"] == "1.2.4"
    commit("The rail can be hidden\n\nBody.\n\nRelease: feature\nCo-Authored-By: a <a@example.com>")
    commit("A slow mount is waited for")
    assert release.plan(root)["version"] == "1.3.0"
    commit("The store has a new shape\n\nRelease: breaking")
    assert release.plan(root)["version"] == "2.0.0"


def test_what_is_not_the_program_releases_nothing(repo):
    root, _, commit = repo
    commit("The guide says how", "docs/guide.md")
    commit("A spec waits for the page", "e2e/specs/a.spec.ts")
    commit("A comment is reworded\n\nRelease: none")
    assert release.plan(root)["do"] == "nothing"


def test_a_level_nobody_has_heard_of_stops_the_release(repo):
    root, _, commit = repo
    commit("The rail can be hidden\n\nRelease: minor")
    with pytest.raises(release.Problem, match="minor"):
        release.plan(root)


def test_the_commit_changes_one_line_and_is_tagged_and_then_there_is_nothing_left(repo):
    root, git, commit = repo
    commit("The rail can be hidden\n\nRelease: feature")
    release.carry_out(root, release.plan(root))
    assert git("log", "-1", "--format=%s") == "ResearchTex is 1.3.0"
    assert "The rail can be hidden" in git("log", "-1", "--format=%b")
    assert git("show", "--format=", "--numstat", "HEAD") == f"1\t1\t{release.FILE}"
    assert git("rev-parse", "v1.3.0^{commit}") == git("rev-parse", "HEAD")
    assert release.plan(root)["do"] == "nothing"


def test_a_number_written_by_hand_gets_the_tag_it_is_missing(repo):
    root, git, commit = repo
    (root / release.FILE).write_text('"""Doc."""\n\nVERSION = "1.3.0"\n')
    git("commit", "-qam", "ResearchTex is 1.3.0")
    numbered = git("rev-parse", "HEAD")
    commit("Something after it")
    planned = release.plan(root)
    assert planned["do"] == "tag" and planned["sha"] == numbered
    release.carry_out(root, planned)
    assert git("rev-parse", "v1.3.0^{commit}") == numbered
    assert release.plan(root)["version"] == "1.3.1"
