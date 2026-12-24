"""Whether this install is behind, and whether that matters.

Real git repositories throughout -- a bare remote and a clone of it in a
temporary directory.  Mocking git here would test the mock: every
interesting case in this module is a fact about what git prints.
"""

import subprocess
from pathlib import Path

import pytest

from nexttex import updates


def git(root, *arguments):
    subprocess.run(["git", *arguments], cwd=root, check=True,
                   capture_output=True, text=True)


@pytest.fixture
def pair(tmp_path):
    """A bare remote, and a clone sitting on it."""
    remote = tmp_path / "remote.git"
    remote.mkdir()
    git(remote, "init", "--bare", "--initial-branch=main")

    work = tmp_path / "work"
    work.mkdir()
    git(work, "init", "--initial-branch=main")
    git(work, "config", "user.email", "t@example.com")
    git(work, "config", "user.name", "Test")
    (work / "README.md").write_text("hello\n")
    git(work, "add", "-A")
    git(work, "commit", "-m", "first")
    git(work, "remote", "add", "origin", str(remote))
    git(work, "push", "-u", "origin", "main")

    clone = tmp_path / "clone"
    git(tmp_path, "clone", str(remote), str(clone))
    git(clone, "config", "user.email", "t@example.com")
    git(clone, "config", "user.name", "Test")
    return work, clone


def commit(work, path, body="x\n", message="a change"):
    target = work / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body)
    git(work, "add", "-A")
    git(work, "commit", "-m", message)
    git(work, "push")


# -- what a commit means ----------------------------------------------------
def test_a_commit_touching_only_docs_changes_nothing():
    assert updates.classify(["docs/design.md", "README.md"]) == ("neither", False)


def test_a_commit_touching_the_agents_configuration_changes_nothing():
    """`CLAUDE.md` and `.claude/` are read by the agent that develops ResearchTex
    and by nothing a writer runs, so a commit to them used to earn an "app"
    line in the update footer for a program that had not changed."""
    assert updates.classify(["CLAUDE.md", ".claude/settings.json"]) == ("neither", False)
    assert updates.classify([".claude/hooks/plan_amendment.py"]) == ("neither", False)


def test_a_commit_touching_the_repositorys_furniture_changes_nothing():
    """`.gitignore` and `.gitattributes` say what git leaves out and how it
    checks files out; a running install never reads either."""
    assert updates.classify([".gitignore"]) == ("neither", False)
    assert updates.classify([".gitattributes", ".gitignore"]) == ("neither", False)


def test_a_commit_touching_the_working_state_changes_nothing():
    """`TRACKER.md` and `ROADMAP.md` are working state, written beside the
    code and read by nobody who runs it.  The tracker was not on the list,
    so a commit that struck one line from it was reported in the update
    footer as a change to ResearchTex."""
    assert updates.classify(["TRACKER.md"]) == ("neither", False)
    assert updates.classify(["ROADMAP.md", "TRACKER.md"]) == ("neither", False)


def test_a_commit_touching_a_review_changes_nothing():
    """`REVIEW.md` holds a whole-app review's findings while they wait for
    the plan that fixes them, and is committed after every area the review
    reads.  Without it on the list each of those commits would reach the
    update footer as a change to ResearchTex and would owe a version."""
    assert updates.classify(["REVIEW.md"]) == ("neither", False)
    assert updates.classify(["REVIEW.md", "TRACKER.md"]) == ("neither", False)


def test_a_commit_touching_the_server_changes_the_app():
    assert updates.classify(["server/main.py"]) == ("app", False)
    assert updates.classify(["nexttex/compile.py", "docs/x.md"]) == ("app", False)


def test_a_commit_touching_only_the_frontend_needs_a_rebuild():
    assert updates.classify(["frontend/src/App.tsx"]) == ("interface", True)


def test_an_unrecognised_path_counts_as_changing_the_app():
    """A wrong "nothing to see here" is worse than a wrong "something
    changed", so anything the table does not know about reaches the app."""
    assert updates.classify(["some/new/thing.py"]) == ("app", False)


def test_a_commit_that_is_both_still_asks_for_a_rebuild():
    """The label a reader sees and the question "must the bundle be rebuilt"
    are different questions.  Reading the second off the first meant a
    commit touching a Python module and a React component installed new
    server code behind the interface that was already built -- found on a
    real deployment, against a real commit."""
    label, interface = updates.classify(["frontend/src/App.tsx", "server/main.py"])
    assert label == "app"
    assert interface is True


# -- against a real remote --------------------------------------------------
def test_an_install_level_with_its_remote_offers_nothing(pair):
    _, clone = pair
    report = updates.check(clone)
    assert report.behind == 0
    assert report.can_update is False
    assert report.reason == "already up to date"


def test_commits_on_the_remote_are_found_and_classified(pair):
    work, clone = pair
    commit(work, "docs/notes.md", message="just docs")
    commit(work, "server/main.py", message="a real change")

    report = updates.check(clone)
    assert report.behind == 2
    assert report.changing == 1
    assert [c.subject for c in report.commits] == ["a real change", "just docs"]
    assert [c.touches for c in report.commits] == ["app", "neither"]
    assert report.can_update is True


def test_the_check_names_the_version_here_and_the_one_upstream(pair):
    """The footer leads with the number on offer, so the check reads it off
    the upstream commit's copy of `nexttex/version.py`."""
    work, clone = pair
    commit(work, "nexttex/version.py", 'VERSION = "9.9.9"\n', message="ResearchTex is 9.9.9")

    report = updates.check(clone)
    assert report.version == updates.VERSION
    assert report.upstream_version == "9.9.9"
    assert report.as_dict()["upstream_version"] == "9.9.9"


def test_an_upstream_older_than_the_number_has_no_version_to_offer(pair):
    """Every install that predates the number sees this once: the upstream
    commit has no `nexttex/version.py`, and "" is the honest answer."""
    work, clone = pair
    commit(work, "server/main.py", message="a real change")

    report = updates.check(clone)
    assert report.version == updates.VERSION
    assert report.upstream_version == ""


def test_documentation_alone_is_offered_but_not_called_a_change(pair):
    work, clone = pair
    commit(work, "docs/one.md", message="one")
    commit(work, "README.md", message="two")

    report = updates.check(clone)
    assert report.behind == 2
    assert report.changing == 0
    assert report.can_update is True      # offered, just never urgent


def test_a_frontend_commit_asks_for_a_rebuild(pair):
    work, clone = pair
    commit(work, "frontend/src/App.tsx", message="interface")
    report = updates.check(clone)
    assert report.rebuild is True


def test_a_commit_touching_both_halves_still_asks_for_a_rebuild(pair):
    work, clone = pair
    target = work / "frontend" / "src" / "App.tsx"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("x\n")
    (work / "server").mkdir(exist_ok=True)
    (work / "server" / "main.py").write_text("y\n")
    git(work, "add", "-A")
    git(work, "commit", "-m", "both halves")
    git(work, "push")

    report = updates.check(clone)
    assert report.commits[0].touches == "app"
    assert report.rebuild is True


def test_uncommitted_changes_here_refuse_the_update(pair):
    """`git pull --ff-only` would refuse anyway; better to say so before the
    writer presses a button than after."""
    work, clone = pair
    commit(work, "server/main.py", message="a change")
    (clone / "server").mkdir(exist_ok=True)
    (clone / "server" / "scratch.py").write_text("mine\n")
    git(clone, "add", "-A")

    report = updates.check(clone)
    assert report.can_update is False
    assert "uncommitted" in report.reason
    assert any("scratch.py" in path for path in report.dirty)


def test_a_directory_that_is_not_a_checkout_offers_nothing(tmp_path):
    report = updates.check(tmp_path)
    assert report.checkout is False
    assert report.can_update is False
    assert report.behind == 0


def test_a_remote_that_cannot_be_reached_is_reported_not_raised(pair, tmp_path):
    work, clone = pair
    git(clone, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    report = updates.check(clone)
    assert report.can_update is False
    assert report.error
    assert "Could not reach" in report.reason


def test_an_unpublished_interface_refuses_rather_than_half_updating(pair, monkeypatch):
    """Pulling to a commit CI has not built yet would leave the install
    running the old interface against new code."""
    work, clone = pair
    commit(work, "frontend/src/App.tsx", message="interface")
    monkeypatch.setattr(
        updates, "interface_published",
        lambda root, sha: (False, "The interface for that commit has not been published yet."),
    )
    report = updates.check(clone)
    assert report.can_update is False
    assert report.build_ok is False
    assert "published" in report.build_reason


def test_a_commit_that_leaves_the_interface_alone_never_waits_on_it(pair, monkeypatch):
    # Most commits touch nothing under frontend/, and the interface already
    # installed serves them perfectly well.
    work, clone = pair
    commit(work, "server/main.py", message="server only")
    called = []
    monkeypatch.setattr(
        updates, "interface_published",
        lambda root, sha: (called.append(sha), (False, "nope"))[1],
    )
    report = updates.check(clone)
    assert called == []
    assert report.can_update is True


# -- the cache --------------------------------------------------------------
def test_the_check_is_not_repeated_for_every_look(pair):
    work, clone = pair
    cache = updates.Cache(clone)
    first = cache.get()
    commit(work, "server/main.py", message="landed after the check")
    assert cache.get().behind == first.behind == 0
    assert cache.get(force=True).behind == 1


# -- restarting -------------------------------------------------------------
def test_a_service_knows_it_will_be_restarted(monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "abc")
    assert updates.supervised() is True


def test_a_bare_process_knows_it_will_not_be(monkeypatch):
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    monkeypatch.delenv("XPC_SERVICE_NAME", raising=False)
    assert updates.supervised() is False


# -- naming the repository ---------------------------------------------------


def test_the_slug_is_read_from_either_spelling_of_a_github_remote(pair):
    work, clone = pair
    for remote in ("git@github.com:someone/ResearchTex.git",
                   "https://github.com/someone/ResearchTex",
                   "https://github.com/someone/ResearchTex.git",
                   "ssh://git@github.com/someone/ResearchTex.git"):
        git(clone, "remote", "set-url", "origin", remote)
        assert updates.repository_slug(clone) == "someone/ResearchTex", remote


def test_a_remote_that_is_not_github_has_no_slug(pair):
    work, clone = pair
    assert updates.repository_slug(clone) == ""      # a local path
    git(clone, "remote", "set-url", "origin", "https://gitlab.com/someone/ResearchTex.git")
    assert updates.repository_slug(clone) == ""
    assert updates.slug_or_canonical(clone) == updates.CANONICAL_SLUG


def test_a_checkout_with_no_remote_has_no_slug(tmp_path):
    assert updates.repository_slug(tmp_path) == ""


# -- held back: a version not yet tested, or one that did not start --------


def test_a_version_still_being_tested_is_not_offered(pair, monkeypatch):
    """Q-012: the update was offered once its interface existed, which is
    half a minute after a push, while the tests take five, so a commit that
    broke the server's start could reach an install first."""
    work, clone = pair
    commit(work, "server/main.py", message="server")
    for state, offered in (("pending", False), ("failed", False),
                           ("passed", True), ("unknown", True)):
        monkeypatch.setattr(updates, "ci_state", lambda root, sha, s=state: s)
        report = updates.check(clone)
        assert report.ci == state
        assert report.can_update is offered, state


def test_a_version_this_install_went_back_from_is_not_offered_again(pair, monkeypatch):
    work, clone = pair
    commit(work, "server/main.py", message="broken start")
    monkeypatch.setattr(updates, "ci_state", lambda root, sha: "passed")
    report = updates.check(clone)
    target = subprocess.run(["git", "rev-parse", "@{upstream}"], cwd=clone,
                            capture_output=True, text=True, check=True).stdout.strip()
    held = updates.check(clone, avoid=target)
    assert report.can_update is True
    assert held.avoided is True and held.can_update is False
    commit(work, "server/main.py", body="fixed\n", message="fixed")
    assert updates.check(clone, avoid=target).can_update is True


def test_the_tests_are_read_from_githubs_check_runs(monkeypatch, tmp_path):
    import io
    import json as _json

    answers = {}

    class Answer(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_open(request, timeout=10):
        return Answer(_json.dumps({"check_runs": answers["runs"]}).encode())

    monkeypatch.setattr(updates, "repository_slug", lambda root: "o/r")
    monkeypatch.setattr(updates.urllib.request, "urlopen", fake_open)
    cases = [
        ([{"name": "test", "status": "completed", "conclusion": "success"},
          {"name": "build", "status": "in_progress", "conclusion": None}], "passed"),
        ([{"name": "test", "status": "in_progress", "conclusion": None}], "pending"),
        ([{"name": "test", "status": "completed", "conclusion": "failure"}], "failed"),
        ([{"name": "build", "status": "completed", "conclusion": "success"}], "unknown"),
    ]
    for runs, expected in cases:
        answers["runs"] = runs
        assert updates.ci_state(tmp_path, "abc123") == expected


def test_an_up_to_date_answer_is_asked_again_soon_and_an_offer_is_kept(tmp_path, monkeypatch):
    """Q-073, seen on the Windows laptop: the dialog said "up to date" while
    a new version was on the remote, until the writer pressed Check again.
    The check is kept for six hours so the screen does not wait on the
    network, and an "up to date" kept that long hides an update for as
    long. So a current answer is asked again after ten minutes; an answer
    that offers an update keeps its six hours, since it cannot go stale in
    the direction that hides anything."""
    asked = []

    def check(root, avoid=""):
        asked.append(1)
        report = updates.Report()
        report.at = now[0]
        report.can_update = offer[0]
        report.behind = 3 if offer[0] else 0
        return report

    now = [1000.0]
    offer = [False]
    monkeypatch.setattr(updates, "check", check)
    monkeypatch.setattr(updates.time, "time", lambda: now[0])
    cache = updates.Cache(tmp_path)
    cache.get()
    now[0] += 5 * 60
    cache.get()
    assert len(asked) == 1
    now[0] += 6 * 60
    cache.get()
    assert len(asked) == 2, "an up to date answer was kept past ten minutes"
    offer[0] = True
    cache.get(force=True)
    now[0] += 60 * 60
    cache.get()
    assert len(asked) == 3, "an offer was asked again inside its six hours"
