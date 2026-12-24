"""The file watcher: one watch per open project, of the folders it reports.

On Linux a recursive watch is a walk that adds an inotify watch to every
folder, made while holding the interpreter lock. On a laptop whose
projects lived on an rclone mount of OneDrive that walk took eleven
minutes, in which the server answered nothing and every collaborator's
link was dropped; and opening any project made it again over every open
project. These tests hold the three changes: the watcher lists only the
folders whose changes it reports, watches that list without recursion,
and starts and stops one project's watch without touching the others.
"""

import os
import shutil
import sys
import time
from pathlib import Path

import pytest

from conftest import TEMPLATE, server_main, venues


def _wait(predicate, seconds: float = 10.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def _seed(root: Path) -> Path:
    root.mkdir()
    for item in venues.files("basic"):
        target = root / item.relative_to(TEMPLATE)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(item, target)
    return root


def test_the_watch_lists_only_the_folders_whose_changes_it_reports(tmp_path):
    root = tmp_path / "project"
    for folder in (
        "chapters/one", "figures",
        ".git/objects/ab", ".nexttex/history/log", "build/chapters",
        "env/lib/python3.10", "chapters/node_modules/thing",
    ):
        (root / folder).mkdir(parents=True)
    (root / "env" / "pyvenv.cfg").write_text("home = /usr\n")
    # A link back up the tree is followed once, not for ever.
    os.symlink(root, root / "chapters" / "loop")

    listed = server_main._folders_to_watch(root, "build")

    assert listed[0] == root
    assert {p.relative_to(root).as_posix() for p in listed[1:]} == {
        "chapters", "chapters/one", "figures",
    }


def test_a_build_folder_of_another_name_is_left_out_at_the_top_only(tmp_path):
    root = tmp_path / "project"
    for folder in ("out", "chapters/out"):
        (root / folder).mkdir(parents=True)

    listed = server_main._folders_to_watch(root, "out")

    # As the event filter drops it: by its first part, at the top.
    assert {p.relative_to(root).as_posix() for p in listed[1:]} == {
        "chapters", "chapters/out",
    }


@pytest.mark.skipif(not sys.platform.startswith("linux"),
                    reason="Windows and macOS keep the recursive watch")
def test_on_linux_the_listed_folders_are_watched_without_recursion(
    client, project, project_dir, monkeypatch,
):
    import watchfiles

    (project_dir / ".git" / "objects" / "ab").mkdir(parents=True)
    asked: list[tuple[tuple, dict]] = []

    def fake_watch(*paths, **options):
        asked.append((paths, options))
        while not options["stop_event"].is_set():
            yield set()
            time.sleep(0.05)

    monkeypatch.setattr(watchfiles, "watch", fake_watch)
    client.post(f"/api/projects/{project['id']}/open")
    assert _wait(lambda: bool(asked), 5.0)

    paths, options = asked[0]
    assert options["recursive"] is False
    assert Path(paths[0]) == project_dir
    named = {Path(p).relative_to(project_dir).as_posix() for p in paths[1:]}
    assert "figures" in named
    assert not any(n.split("/")[0] in {".git", ".nexttex", "build"} for n in named)


def test_opening_a_second_project_leaves_the_first_watch_alone(
    client, opened, tmp_path,
):
    first = opened["id"]
    assert _wait(lambda: first in server_main.WATCHING, 5.0)
    stop = server_main.WATCHING[first]

    second_dir = _seed(tmp_path / "second")
    second = client.post("/api/projects", json={"path": str(second_dir)}).json()
    client.post(f"/api/projects/{second['id']}/open")
    assert _wait(lambda: second["id"] in server_main.WATCHING, 5.0)

    # The same watch, still running: nothing walked the first one again.
    assert server_main.WATCHING[first] is stop
    assert not stop.is_set()

    # Put in the trash, which closes it.
    response = client.post(f"/api/projects/{second['id']}/state", json={"state": "trashed"})
    assert response.status_code == 200, response.text
    assert _wait(lambda: second["id"] not in server_main.WATCHING, 5.0)
    assert server_main.WATCHING[first] is stop and not stop.is_set()


def test_a_file_in_a_folder_made_after_the_watch_started_is_seen(
    client, opened, project_dir,
):
    project_id = opened["id"]
    assert _wait(lambda: project_id in server_main.WATCHING, 5.0)
    session = server_main.SESSIONS[project_id]
    seen: list[dict] = []
    original = session.events.publish

    async def spy(event):
        seen.append(event)
        await original(event)

    session.events.publish = spy
    try:
        (project_dir / "appendix").mkdir()
        time.sleep(0.6)
        (project_dir / "appendix" / "extra.tex").write_text("More.\n", encoding="utf-8")
        assert _wait(lambda: any(
            "appendix/extra.tex" in e.get("paths", ())
            for e in seen if e.get("type") == "files_changed"
        ), 8.0), seen
        # And an edit to it afterwards, which only a watch on the new
        # folder can see: the list was made again with it in.
        before = len(seen)
        time.sleep(0.6)
        (project_dir / "appendix" / "extra.tex").write_text("More still.\n", encoding="utf-8")
        assert _wait(lambda: any(
            "appendix/extra.tex" in e.get("paths", ())
            for e in seen[before:] if e.get("type") == "files_changed"
        ), 8.0), seen[before:]
    finally:
        session.events.publish = original


@pytest.mark.skipif(not sys.platform.startswith("linux"),
                    reason="only a listed watch is made again for a new folder")
def test_an_edit_while_a_new_folder_is_listed_is_not_missed(
    client, opened, project_dir, monkeypatch,
):
    """The second list is made while the first watch goes on reporting.

    Stopping the first watch, then listing, then watching again left the
    whole project unwatched for as long as the listing took, seconds on a
    slow mount, and an edit to a file nobody had open in that time was
    never folded, built or sent to anybody.
    """
    project_id = opened["id"]
    assert _wait(lambda: project_id in server_main.WATCHING, 5.0)
    session = server_main.SESSIONS[project_id]
    listed = server_main._folders_to_watch
    listing = []

    def slow_list(root, build_dir):
        listing.append(time.monotonic())
        time.sleep(1.5)
        return listed(root, build_dir)

    monkeypatch.setattr(server_main, "_folders_to_watch", slow_list)
    seen: list[dict] = []
    original = session.events.publish

    async def spy(event):
        seen.append(event)
        await original(event)

    session.events.publish = spy
    try:
        (project_dir / "appendix").mkdir()
        assert _wait(lambda: bool(listing), 5.0)
        (project_dir / "notes.txt").write_text("Written while listing.\n", encoding="utf-8")
        assert _wait(lambda: any(
            "notes.txt" in e.get("paths", ())
            for e in seen if e.get("type") == "files_changed"
        ), 1.2), seen
    finally:
        session.events.publish = original


def test_watching_holds_none_of_the_shared_worker_threads(client, opened):
    """anyio lends forty threads to the whole server, file responses among
    them, and `awatch` kept one for as long as it watched."""
    import anyio

    assert _wait(lambda: opened["id"] in server_main.WATCHING, 5.0)

    async def borrowed() -> int:
        return anyio.to_thread.current_default_thread_limiter().borrowed_tokens

    time.sleep(0.3)
    assert client.portal.call(borrowed) == 0


def test_an_outside_edit_before_the_watch_exists_is_folded(
    client, project, project_dir, monkeypatch,
):
    """A file nobody has open, rewritten between the project opening and
    its watch starting. The pass at the watch's start looked only at new
    files and open documents, so the edit reached neither the history nor
    the build, and two files written in that moment became two rows."""
    listed = server_main._folders_to_watch
    listing = []

    def slow_list(root, build_dir):
        listing.append(time.monotonic())
        time.sleep(1.0)
        return listed(root, build_dir)

    monkeypatch.setattr(server_main, "_folders_to_watch", slow_list)
    client.post(f"/api/projects/{project['id']}/open")
    assert _wait(lambda: bool(listing), 5.0)
    bib = project_dir / "references.bib"
    bib.write_text(bib.read_text() + "\n% pulled\n", encoding="utf-8")
    # A distinct time, on a file system that keeps whole seconds.
    later = time.time() + 2
    os.utime(bib, (later, later))
    assert _wait(lambda: project["id"] in server_main.WATCHING, 5.0)

    versions = client.get(f"/api/projects/{project['id']}/history",
                          params={"path": "references.bib"}).json()["versions"]
    assert versions and versions[0]["why"] == "changed outside ResearchTex", versions


def test_a_file_removed_in_a_terminal_is_called_deleted_within_seconds(
    client, opened, project_dir,
):
    """Through the real watch, not `ingest` called by hand: a laptop on
    4.55.1 took 107 s to tell the desktop that a file had gone, where it
    had taken four on the release before."""
    project_id = opened["id"]
    assert _wait(lambda: project_id in server_main.WATCHING, 5.0)
    session = server_main.SESSIONS[project_id]
    spare = project_dir / "spare.tex"
    spare.write_text("Spare.\n", encoding="utf-8")

    def seen():
        async def look():
            return session.collab.file_id_for("spare.tex")
        return client.portal.call(look)

    assert _wait(lambda: seen() is not None, 5.0), "the file was never seen"
    file_id = seen()

    def trashed() -> bool:
        async def look():
            return bool(session.collab.files[file_id].get("trashed"))
        return client.portal.call(look)

    assert not trashed()
    spare.unlink()
    started = time.monotonic()
    assert _wait(trashed, 10.0), "the file was never called deleted"
    assert time.monotonic() - started < 5.0
