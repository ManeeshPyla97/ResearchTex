"""A browser guest, through the server: the link, the name, and the fence.

The property that matters most is the last one. The server has close to two
hundred routes and, until guests, everybody let in could call every one of
them. A guest is let in to a short list on one project, and the first test
here calls every route the app has as a guest, so a route added later is
refused to guests until somebody decides otherwise and says so here.
"""

import contextlib
import re
import time

import pytest
from fastapi.routing import APIRoute
from starlette.testclient import TestClient

from nexttex import auth, guests
from server import main as server_main

from tests.api.test_sync_socket import Peer, file_id_of


REFUSED = "A guest cannot do that here."

#: Every route a guest may call, as the app names it. A route added to
#: `guests._PROJECT_ROUTES` or `_OTHER_ROUTES` has to be added here too,
#: which is the point: widening what a guest can do is a decision.
GUEST_MAY = {
    ("GET", "/"), ("GET", "/{path:path}"),
    ("GET", "/api/guest"), ("DELETE", "/api/guest"),
    ("GET", "/api/dictionaries"), ("GET", "/api/dictionaries/{code}/{name}"),
    ("POST", "/api/client-log"),
    *{("GET", f"/api/projects/{{project_id}}/{rest}") for rest in (
        "tree", "file", "documents", "events", "pdf", "log", "lint", "headings",
        "symbols", "words", "references", "synctex/forward", "synctex/inverse",
        "comments", "history", "history/blob", "history/timeline", "history/size",
        "dictionary", "grammar-ignored", "first-page", "figures", "search",
    )},
    *{("POST", f"/api/projects/{{project_id}}/{rest}") for rest in (
        "open", "compile", "previews", "flush", "comments",
        "comments/{thread_id}/reply", "comments/{thread_id}/resolve",
        "comments/{thread_id}/accept", "history/changes", "history/restore",
        "history/label", "history/label-project",
    )},
}

#: Reachable with no credentials at all, guest or not. A published page's
#: storage checks the page's own key instead (`save_page_state`).
OPEN = {("POST", "/api/login"), ("GET", "/guest/{token}"), ("POST", "/api/guest/join"),
        ("POST", "/api/projects/{project_id}/pages/{name}/state")}


@pytest.fixture(autouse=True)
def _guest_links_on():
    settings = server_main.SETTINGS
    before = (settings.host, settings.guest_links_enabled, list(settings.guest_links),
              list(settings.guests), settings.guest_base_url, settings.guest_commits)
    settings.host = True
    settings.guest_links_enabled = True
    settings.guest_links = []
    settings.guests = []
    settings.guest_base_url = ""
    auth._FAILURES.clear()
    yield
    (settings.host, settings.guest_links_enabled, settings.guest_links,
     settings.guests, settings.guest_base_url, settings.guest_commits) = before
    auth._FAILURES.clear()


def make_link(client, project_id: str, **body) -> dict:
    answer = client.post(f"/api/projects/{project_id}/guest-links", json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()


def token_of(url: str) -> str:
    return url.rsplit("/guest/", 1)[1]


class Guest:
    """The owner's test client, speaking as a guest.

    The same client rather than a second one, because a second client
    runs its own event loop on its own thread, and a project's CRDT
    objects panic when touched from any thread but the one that built
    them. Each call takes the owner's cookie out and the guest's in, and
    puts them back after.
    """

    def __init__(self, client, cookie: str, link_id: str):
        self.client = client
        self.cookie = cookie
        self.link_id = link_id

    @contextlib.contextmanager
    def _speaking(self):
        jar = self.client.cookies
        owner = jar.get(server_main.COOKIE)
        jar.delete(server_main.COOKIE)
        jar.set(guests.COOKIE, self.cookie)
        try:
            yield
        finally:
            jar.delete(guests.COOKIE)
            if owner is not None:
                jar.set(server_main.COOKIE, owner)

    def request(self, method: str, path: str, **kwargs):
        with self._speaking():
            return self.client.request(method, path, **kwargs)

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path, **kwargs):
        return self.request("POST", path, **kwargs)

    def delete(self, path, **kwargs):
        return self.request("DELETE", path, **kwargs)

    @contextlib.contextmanager
    def websocket_connect(self, path):
        with self._speaking():
            opening = self.client.websocket_connect(path)
            socket = opening.__enter__()
        try:
            yield socket
        finally:
            opening.__exit__(None, None, None)


@pytest.fixture
def guest(client, opened):
    """A browser that opened a link to `opened` and said it was Dana."""
    link = make_link(client, opened["id"])
    with TestClient(server_main.app) as browser:
        answer = browser.post("/api/guest/join",
                              json={"token": token_of(link["url"]), "name": "  Dana  "})
        assert answer.status_code == 200, answer.text
        assert answer.json() == {"ok": True, "project": opened["id"], "name": "Dana"}
        cookie = browser.cookies.get(guests.COOKIE)
    assert cookie
    return Guest(client, cookie, link["id"])


def concrete(template: str, project_id: str) -> str:
    path = template.replace("{project_id}", project_id)
    return re.sub(r"\{[^}]+\}", "x", path)


# --- the fence ----------------------------------------------------------------


def test_every_route_is_refused_to_a_guest_unless_it_is_listed(guest, opened):
    called = 0
    for route in server_main.app.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in sorted(route.methods - {"HEAD"}):
            key = (method, route.path)
            if key in OPEN:
                continue
            path = concrete(route.path, opened["id"])
            allowed = guests.allowed(method, path, opened["id"])
            assert allowed == (key in GUEST_MAY), key
            if allowed:
                continue
            answer = guest.request(method, path)
            assert answer.status_code == 403, (key, answer.status_code, answer.text)
            assert answer.json() == {"error": REFUSED}, key
            called += 1
    # Nearly every route there is, so a broken loop cannot pass by
    # calling nothing.
    assert called > 140


def test_every_project_route_is_refused_on_another_project(guest, opened):
    for route in server_main.app.routes:
        if not isinstance(route, APIRoute) or "{project_id}" not in route.path:
            continue
        for method in route.methods - {"HEAD"}:
            answer = guest.request(method, concrete(route.path, "another-project"))
            assert answer.status_code == 403, (method, route.path)


def test_the_guest_reads_its_project(guest, opened):
    assert guest.get(f"/api/projects/{opened['id']}/tree").status_code == 200
    answer = guest.get("/api/guest").json()["guest"]
    assert answer["name"] == "Dana"
    assert answer["project"] == opened["id"]


def test_the_owner_is_nobody_s_guest(client):
    assert client.get("/api/guest").json() == {"guest": None}


def test_opening_leaves_out_what_is_the_owner_s(guest, opened):
    answer = guest.post(f"/api/projects/{opened['id']}/open").json()
    assert answer["root"] == ""
    assert answer["transcript"] == []
    assert answer["context"] == []
    assert "tree" in answer


# --- the link -----------------------------------------------------------------


def test_a_link_cannot_be_made_while_guest_links_are_off(client, opened):
    server_main.SETTINGS.guest_links_enabled = False
    answer = client.post(f"/api/projects/{opened['id']}/guest-links", json={})
    assert answer.status_code == 409


def test_guest_links_need_host_mode(client):
    server_main.SETTINGS.host = False
    server_main.SETTINGS.guest_links_enabled = False
    answer = client.post("/api/host/guests", json={"enabled": True})
    assert answer.status_code == 409
    assert server_main.SETTINGS.guest_links_enabled is False


def test_the_address_is_answered_once_and_never_stored(client, opened):
    link = make_link(client, opened["id"], label="Dana")
    secret = token_of(link["url"])
    assert secret not in str(server_main.SETTINGS.guest_links)
    listed = client.get(f"/api/projects/{opened['id']}/guest-links").json()
    assert secret not in str(listed)
    assert listed["links"][0]["label"] == "Dana"


def test_a_link_is_written_with_the_host_s_public_address(client, opened):
    answer = client.post("/api/host/guests", json={"address": "https://paper.example.org/"})
    assert answer.status_code == 200, answer.text
    link = make_link(client, opened["id"])
    assert link["url"].startswith("https://paper.example.org/guest/")


def test_the_link_opens_a_page_that_asks_for_a_name(client, opened):
    link = make_link(client, opened["id"])
    browser = TestClient(server_main.app)
    page = browser.get(f"/guest/{token_of(link['url'])}")
    assert page.status_code == 200
    assert "Your name" in page.text
    # The page's script is the same for every link, so the content policy
    # can name its hash.
    assert token_of(link["url"]) not in page.text
    assert browser.get("/guest/not-a-link").status_code == 404


def test_a_guest_must_give_a_name(client, opened):
    link = make_link(client, opened["id"])
    browser = TestClient(server_main.app)
    answer = browser.post("/api/guest/join", json={"token": token_of(link["url"]), "name": "\t"})
    assert answer.status_code == 400
    assert guests.COOKIE not in browser.cookies


def test_an_expired_link_lets_nobody_in(client, opened):
    link = make_link(client, opened["id"])
    server_main.SETTINGS.guest_links[0]["expires"] = time.time() - 1
    browser = TestClient(server_main.app)
    answer = browser.post("/api/guest/join", json={"token": token_of(link["url"]), "name": "Dana"})
    assert answer.status_code == 404


def test_a_guest_reads_no_dot_folder(guest, opened, project_dir):
    (project_dir / ".nexttex").mkdir(exist_ok=True)
    (project_dir / ".nexttex" / "transcript.jsonl").write_text("the owner's agent")
    for path in (".nexttex/transcript.jsonl", ".git/config", "figures/../.nexttex/x"):
        answer = guest.get(f"/api/projects/{opened['id']}/file", params={"path": path})
        assert answer.status_code == 403, path
    assert guest.get(f"/api/projects/{opened['id']}/file",
                     params={"path": "main.tex"}).status_code == 200


def test_a_guest_searches_the_project(guest, opened):
    answer = guest.get(f"/api/projects/{opened['id']}/search", params={"q": "document"})
    assert answer.status_code == 200, answer.text


@pytest.mark.parametrize("unsafe", ["shell_escape", "latexmk_rc"])
def test_a_project_whose_build_runs_commands_admits_no_guest(client, guest, opened, unsafe):
    settings = server_main.SETTINGS
    before = (list(settings.shell_escape_allowed), settings.latexmk_rc)
    try:
        if unsafe == "shell_escape":
            settings.shell_escape_allowed = [*settings.shell_escape_allowed, opened["id"]]
        else:
            settings.latexmk_rc = True
        # The guest already in is put out, and no new link is made.
        assert guest.get(f"/api/projects/{opened['id']}/tree").status_code == 401
        answer = client.post(f"/api/projects/{opened['id']}/guest-links", json={})
        assert answer.status_code == 409
    finally:
        settings.shell_escape_allowed, settings.latexmk_rc = before


def test_turning_host_mode_off_ends_every_guest(client, guest, opened):
    client.post("/api/host", json={"on": False})
    assert server_main.SETTINGS.guest_links_enabled is False
    assert guest.get(f"/api/projects/{opened['id']}/tree").status_code == 401


def test_revoking_another_project_s_link_changes_nothing(client, guest, opened):
    answer = client.delete(f"/api/projects/not-this-one/guest-links/{guest.link_id}")
    assert answer.status_code == 404
    assert guest.get(f"/api/projects/{opened['id']}/tree").status_code == 200


def test_a_guest_restores_a_version_as_their_own(client, guest, opened, project_dir):
    session = server_main.SESSIONS[opened["id"]]
    _guest_types(guest, opened["id"], "% before Dana's restore\n")
    _wait_for(lambda: (project_dir / "main.tex").read_text().startswith("% before"))
    oldest = session.history.versions("main.tex")[0]
    answer = guest.post(f"/api/projects/{opened['id']}/history/restore",
                        json={"path": "main.tex", "sha": oldest.sha})
    assert answer.status_code == 200, answer.text
    newest = session.history.versions("main.tex")[-1]
    assert (newest.op, newest.by, newest.who) == ("restore", "guest", "Dana")


def test_a_guest_cannot_bring_back_a_deleted_file(client, guest, opened, project_dir):
    session = server_main.SESSIONS[opened["id"]]
    (project_dir / "notes.tex").write_text("kept")
    session.record_version(project_dir / "notes.tex", "kept")
    sha = session.history.versions("notes.tex")[-1].sha
    (project_dir / "notes.tex").unlink()
    answer = guest.post(f"/api/projects/{opened['id']}/history/restore",
                        json={"path": "notes.tex", "sha": sha})
    assert answer.status_code == 403


def test_revoking_the_link_ends_its_guest(client, guest, opened):
    answer = client.delete(f"/api/projects/{opened['id']}/guest-links/{guest.link_id}")
    assert answer.status_code == 200
    assert answer.json()["links"] == []
    assert guest.get(f"/api/projects/{opened['id']}/tree").status_code == 401
    assert server_main.SETTINGS.guests == []


def test_turning_guest_links_off_ends_every_guest(client, guest, opened):
    client.post("/api/host/guests", json={"enabled": False})
    assert guest.get(f"/api/projects/{opened['id']}/tree").status_code == 401
    assert server_main.SETTINGS.guest_links == []


def test_a_guest_can_leave(guest, opened):
    assert guest.delete("/api/guest").status_code == 200
    assert guest.get(f"/api/projects/{opened['id']}/tree").status_code == 401


def test_the_owner_sees_who_came_in(client, guest, opened):
    links = client.get(f"/api/projects/{opened['id']}/guest-links").json()["links"]
    assert [g["name"] for g in links[0]["guests"]] == ["Dana"]


# --- the document socket ------------------------------------------------------


def _wait_for(check, seconds: float = 10.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError("waited and it did not happen")


def test_a_guest_cannot_change_the_manifest(guest, opened):
    from pycrdt import Map

    session = server_main.SESSIONS[opened["id"]]
    before = sorted(session.collab.files)
    with guest.websocket_connect(f"/api/projects/{opened['id']}/sync/manifest") as socket:
        peer = Peer(socket)
        peer.pump()
        files = peer.doc.get("files", type=Map)
        assert len(files) > 0
        for key in list(files.keys()):
            del files[key]
        peer.pump()
    assert sorted(session.collab.files) == before


def test_an_expired_guest_is_put_out_at_the_next_keystroke(guest, opened, project_dir):
    project_id = opened["id"]
    file_id = file_id_of(project_id, "main.tex")
    with guest.websocket_connect(f"/api/projects/{project_id}/sync/text/{file_id}") as socket:
        peer = Peer(socket)
        peer.pump()
        server_main.SETTINGS.guest_links[0]["expires"] = time.time() - 1
        peer.open_text().insert(0, "% after the link ended\n")
        peer.pump()
    time.sleep(0.5)
    assert "% after the link ended" not in (project_dir / "main.tex").read_text()


def test_a_guest_types_and_the_version_is_theirs(guest, opened, project_dir):
    project_id = opened["id"]
    file_id = file_id_of(project_id, "main.tex")
    session = server_main.SESSIONS[project_id]
    with guest.websocket_connect(f"/api/projects/{project_id}/sync/text/{file_id}") as socket:
        peer = Peer(socket)
        peer.pump()
        peer.open_text().insert(0, "% Dana was here\n")
        peer.pump()

    session.collab.flush()
    assert (project_dir / "main.tex").read_text().startswith("% Dana was here\n")
    newest = session.history.versions("main.tex")[-1]
    assert (newest.by, newest.who) == ("guest", "Dana")


def test_a_guest_cannot_open_another_project_s_socket(guest, opened):
    with pytest.raises(Exception):
        with guest.websocket_connect("/api/projects/another/sync/text/x") as socket:
            socket.receive_bytes()


def test_a_revoked_guest_cannot_open_a_socket(client, guest, opened):
    project_id = opened["id"]
    file_id = file_id_of(project_id, "main.tex")
    client.delete(f"/api/projects/{project_id}/guest-links/{guest.link_id}")
    with pytest.raises(Exception):
        with guest.websocket_connect(f"/api/projects/{project_id}/sync/text/{file_id}") as socket:
            socket.receive_bytes()


# --- git -------------------------------------------------------------------


def test_the_commit_names_every_guest_as_a_co_author():
    message = server_main.guest_commit_message({"Lee", "dana"})
    assert message.splitlines()[0] == "Edits by dana and Lee in a browser"
    assert "Co-authored-by: dana <guest@researchtex.invalid>" in message
    assert "Co-authored-by: Lee <guest@researchtex.invalid>" in message


def _host_repository(root) -> None:
    """The host's own clone, with the identity it commits as. Set in the
    repository rather than taken from the environment, because ResearchTex
    runs git with an environment of its own (`gitrepo._environment`), and
    a CI runner has no global identity."""
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "Host")
    _git(root, "config", "user.email", "host@example.invalid")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "start")


def _git(root, *arguments):
    import subprocess

    return subprocess.run(
        ["git", "-c", "user.name=Host", "-c", "user.email=host@example.invalid", *arguments],
        cwd=root, capture_output=True, text=True, check=True,
    ).stdout


def _guest_types(guest, project_id, text):
    file_id = file_id_of(project_id, "main.tex")
    with guest.websocket_connect(f"/api/projects/{project_id}/sync/text/{file_id}") as socket:
        peer = Peer(socket)
        peer.pump()
        peer.open_text().insert(0, text)
        peer.pump()


def test_the_host_commits_a_guest_s_work_once_they_pause(
    guest, opened, project_dir, monkeypatch,
):
    _host_repository(project_dir)
    # The owner's own unfinished work in the host's copy, which is not the
    # guest's to commit.
    (project_dir / "owner-notes.tex").write_text("not Dana's")
    monkeypatch.setattr(server_main, "GUEST_COMMIT_QUIET", 0.1)
    server_main.SETTINGS.guest_commits = "commit"

    _guest_types(guest, opened["id"], "% committed for Dana\n")

    deadline = time.monotonic() + 10
    message = ""
    while time.monotonic() < deadline:
        message = _git(project_dir, "log", "-1", "--format=%B")
        if "Dana" in message:
            break
        time.sleep(0.1)
    assert message.startswith("Edits by Dana in a browser")
    assert "Co-authored-by: Dana <guest@researchtex.invalid>" in message
    committed = _git(project_dir, "show", "--name-only", "--format=", "HEAD").split()
    assert committed == ["main.tex"]


def test_with_guest_commits_off_git_is_left_alone(guest, opened, project_dir, monkeypatch):
    _host_repository(project_dir)
    monkeypatch.setattr(server_main, "GUEST_COMMIT_QUIET", 0.05)
    server_main.SETTINGS.guest_commits = "off"

    _guest_types(guest, opened["id"], "% not committed\n")
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if (project_dir / "main.tex").read_text().startswith("% not committed"):
            break
        time.sleep(0.05)
    time.sleep(0.3)
    assert _git(project_dir, "log", "-1", "--format=%s").strip() == "start"


def test_a_quiet_guest_is_put_out_when_the_link_ends(guest, opened, monkeypatch):
    """Not only at the next keystroke: a guest reading is put out too."""
    monkeypatch.setattr(server_main, "GUEST_SWEEP_SECONDS", 0.05)
    project_id = opened["id"]
    file_id = file_id_of(project_id, "main.tex")
    link_guest = server_main.SETTINGS.guests[0]
    with guest.websocket_connect(f"/api/projects/{project_id}/sync/text/{file_id}") as socket:
        Peer(socket).pump()
        assert link_guest["id"] in server_main.GUEST_SOCKETS
        server_main.SETTINGS.guest_links[0]["expires"] = time.time() - 1
        _wait_for(lambda: link_guest["id"] not in server_main.GUEST_SOCKETS, 5)
