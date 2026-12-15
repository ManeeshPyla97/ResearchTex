"""A project's folders are listed in a thread before it is opened.

Opening a project reads its files and its `.nexttex/` state from the event
loop, and has to: a session's documents belong to the thread that made
them. On a laptop whose projects lived on an rclone mount of OneDrive the
first read of each folder was a round trip, and the server's start, which
opens every shared project, held the loop for 502 s. Listing the folders
first, in a thread, leaves the loop free while the mount fetches them.
"""

import asyncio
import threading
import time

from conftest import close_all_sessions, close_main_thread_sessions, server_main


def test_the_listing_takes_the_state_folder_and_leaves_git(project_dir):
    for folder in (
        "chapters", ".nexttex/collab/docs", ".nexttex/history",
        ".git/objects/ab", "env/lib", "node_modules/thing", "build/x",
    ):
        (project_dir / folder).mkdir(parents=True, exist_ok=True)
    (project_dir / "env" / "pyvenv.cfg").write_text("home = /usr\n")

    # The root, figures and chapters from the tree; .nexttex and its three
    # below from the state walk; nothing from .git, the environment, the
    # node modules or the build folder.
    assert server_main._list_project_folders(project_dir) == 3 + 4


def test_a_folder_that_cannot_be_read_is_left_to_the_open(tmp_path):
    assert server_main._list_project_folders(tmp_path / "nowhere") == 0


def test_opening_lists_the_folders_first_and_only_once(client, project, monkeypatch):
    calls: list[bool] = []
    real = server_main._list_project_folders

    def listing(root):
        calls.append(project["id"] in server_main.SESSIONS)
        return real(root)

    monkeypatch.setattr(server_main, "_list_project_folders", listing)
    assert client.post(f"/api/projects/{project['id']}/open").status_code == 200
    # Listed before the session existed, and not again for one that does.
    assert calls == [False]
    assert client.post(f"/api/projects/{project['id']}/open").status_code == 200
    assert calls == [False]


def test_a_project_whose_folder_went_is_still_answered_as_before(client, project, project_dir):
    import shutil

    shutil.rmtree(project_dir)
    response = client.post(f"/api/projects/{project['id']}/open")
    assert response.status_code == 404, response.text


def test_the_start_lists_each_shared_project_off_the_loop(client, opened, monkeypatch):
    """The loop goes on turning while a shared project's folders are
    listed, and the project is opened once they are."""
    project_id = opened["id"]
    # The app's own pass at its start comes first, or it opens the project
    # on the app's loop while this test opens it here, and a project's
    # documents built on two threads is how pycrdt panics.
    deadline = time.monotonic() + 10
    while server_main.REJOIN_PASSES < 1 and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server_main.REJOIN_PASSES >= 1
    client.post(f"/api/projects/{project_id}/collab/share", json={"name": "A"})
    close_all_sessions(client)

    during: list[tuple[str, bool]] = []
    loop_thread = threading.get_ident()

    def slow(root):
        during.append(("listing", threading.get_ident() != loop_thread))
        time.sleep(0.5)
        return 1

    monkeypatch.setattr(server_main, "_list_project_folders", slow)

    async def scenario() -> int:
        nonlocal loop_thread
        loop_thread = threading.get_ident()
        ticks = 0
        stop = asyncio.Event()

        async def tick() -> None:
            nonlocal ticks
            while not stop.is_set():
                await asyncio.sleep(0.02)
                ticks += 1

        ticker = asyncio.create_task(tick())
        await server_main._rejoin_shared_projects()
        stop.set()
        await ticker
        return ticks

    ticks = asyncio.run(scenario())
    try:
        assert during == [("listing", True)]
        # Half a second of listing is about twenty-five turns of the loop.
        assert ticks >= 15, ticks
        assert project_id in server_main.SESSIONS
    finally:
        close_main_thread_sessions()
