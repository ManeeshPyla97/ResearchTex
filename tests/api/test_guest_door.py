"""The guest door and the public address in front of it.

The door is the one port a public address reaches, so the property that
matters is that the owner's credentials are no credentials there: a stolen
cookie, the instance token and the password route all meet the same
refusal a stranger does, and a guest meets the same fence as anywhere.
The test client's requests arrive on port 80, so a door on port 80 makes
every request in a test a request through the door.
"""

import asyncio
import contextlib
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from nexttex import funnel, guests
from server import main as server_main

from tests.api.test_guest_routes import Guest, _guest_links_on, make_link, token_of  # noqa: F401

DOOR = "This address is only for guests with a link."


@contextlib.contextmanager
def through_the_door():
    before = server_main.GUEST_DOOR["port"]
    server_main.GUEST_DOOR["port"] = 80
    try:
        yield
    finally:
        server_main.GUEST_DOOR["port"] = before


@pytest.fixture(autouse=True)
def _public_off():
    settings = server_main.SETTINGS
    before = (settings.public_link, settings.public_door_port, dict(server_main.PUBLIC),
              server_main.GUEST_DOOR["port"])
    settings.public_link = False
    settings.public_door_port = 0
    server_main.PUBLIC.update(address="", message="", enableLink="")
    yield
    settings.public_link, settings.public_door_port = before[0], before[1]
    server_main.PUBLIC.clear()
    server_main.PUBLIC.update(before[2])
    server_main.GUEST_DOOR["port"] = before[3]


def joined(project_id: str, url: str) -> str:
    with TestClient(server_main.app) as browser:
        answer = browser.post("/api/guest/join", json={"token": token_of(url), "name": "Dana"})
        assert answer.status_code == 200, answer.text
        return browser.cookies.get(guests.COOKIE)


# --- the owner is nobody at the door -------------------------------------------


def test_the_owner_s_cookie_opens_nothing_at_the_door(client, opened):
    assert client.get("/api/projects").status_code == 200
    with through_the_door():
        answer = client.get("/api/projects")
        assert answer.status_code == 404 and answer.json() == {"error": DOOR}
        assert client.get(f"/api/projects/{opened['id']}/tree").status_code == 404
        page = client.get("/")
        assert page.status_code == 404 and DOOR in page.text


def test_the_instance_token_opens_nothing_at_the_door(client):
    token = server_main.SETTINGS.token
    with through_the_door():
        assert client.get("/api/projects", params={"token": token}).status_code == 404
        assert client.get("/api/projects", headers={"x-nexttex-token": token}).status_code == 404
        assert client.get("/api/projects",
                          headers={"authorization": f"Bearer {token}"}).status_code == 404


def test_there_is_no_password_route_at_the_door(client):
    with through_the_door():
        answer = client.post("/api/login", json={"password": "anything"})
        assert answer.status_code == 404


def test_a_published_page_s_storage_is_not_served_at_the_door(client, opened):
    with through_the_door():
        answer = client.post(f"/api/projects/{opened['id']}/pages/a-page/state", json={})
        assert answer.status_code == 404


def test_the_owner_s_socket_is_refused_at_the_door():
    socket = SimpleNamespace(scope={"server": ("127.0.0.1", 80)}, headers={},
                             cookies={server_main.COOKIE: server_main.SETTINGS.token},
                             query_params={})
    assert server_main.authorise_socket(socket)
    with through_the_door():
        assert not server_main.authorise_socket(socket)


def test_the_door_is_a_rate_limit_bucket_of_its_own(client):
    request = SimpleNamespace(scope={"server": ("127.0.0.1", 80)},
                              client=SimpleNamespace(host="127.0.0.1"))
    assert server_main._client_address(request) == "127.0.0.1"
    with through_the_door():
        assert server_main._client_address(request) == "guest-door"


# --- a guest at the door ------------------------------------------------------


def test_a_guest_comes_in_through_the_door_and_meets_the_same_fence(client, opened):
    link = make_link(client, opened["id"])
    with through_the_door():
        with TestClient(server_main.app) as browser:
            assert browser.get(f"/guest/{token_of(link['url'])}").status_code == 200
            assert browser.get("/assets/does-not-exist.js").status_code != 401
            joined_answer = browser.post("/api/guest/join",
                                         json={"token": token_of(link["url"]), "name": "Dana"})
            assert joined_answer.status_code == 200, joined_answer.text
            cookie = browser.cookies.get(guests.COOKIE)
        guest = Guest(client, cookie, link["id"])
        assert guest.get(f"/api/projects/{opened['id']}/tree").status_code == 200
        refused = guest.get("/api/projects")
        assert refused.status_code == 403
        assert guest.get(f"/api/projects/{opened['id']}/settings").status_code == 403


def test_a_wrong_link_at_the_door_is_not_the_owner_s_sign_in(client):
    with through_the_door():
        with TestClient(server_main.app) as browser:
            page = browser.get("/")
            assert page.status_code == 404
            assert "password" not in page.text.lower()


# --- the public address ---------------------------------------------------------


class FakeFunnel:
    def __init__(self, monkeypatch, result=None):
        self.on: list[tuple] = []
        self.off = 0
        self.result = result or funnel.Result(True, address="https://node7.tail1234.ts.net")
        monkeypatch.setattr(funnel, "command", lambda socket_path="": ["tailscale"])
        monkeypatch.setattr(funnel, "turn_on", self.turn_on)
        monkeypatch.setattr(funnel, "turn_off", self.turn_off)

    def turn_on(self, base, port, previous=0):
        self.on.append((port, previous))
        return self.result

    def turn_off(self, base):
        self.off += 1
        return funnel.Result(True)


def test_the_switch_points_funnel_at_the_door_and_links_use_the_address(client, opened, monkeypatch):
    fake = FakeFunnel(monkeypatch)
    server_main.GUEST_DOOR["port"] = 51234
    answer = client.post("/api/host/public", json={"on": True})
    assert answer.status_code == 200, answer.text
    public = answer.json()["guests"]["public"]
    assert public["on"] and public["address"] == "https://node7.tail1234.ts.net"
    assert fake.on == [(51234, 0)]
    assert server_main.SETTINGS.public_door_port == 51234
    link = make_link(client, opened["id"])
    assert link["url"].startswith("https://node7.tail1234.ts.net/guest/")


def test_the_switch_needs_guest_links(client, monkeypatch):
    FakeFunnel(monkeypatch)
    server_main.GUEST_DOOR["port"] = 51234
    server_main.SETTINGS.guest_links_enabled = False
    assert client.post("/api/host/public", json={"on": True}).status_code == 409
    assert not server_main.SETTINGS.public_link


def test_the_switch_needs_a_door(client, monkeypatch):
    FakeFunnel(monkeypatch)
    server_main.GUEST_DOOR["port"] = 0
    assert client.post("/api/host/public", json={"on": True}).status_code == 503


def test_a_refusal_from_tailscale_leaves_it_off_and_says_why(client, monkeypatch):
    FakeFunnel(monkeypatch, funnel.Result(
        False, message="Funnel is not allowed for this machine yet.",
        enable_link="https://login.tailscale.com/f/funnel?node=abc"))
    server_main.GUEST_DOOR["port"] = 51234
    public = client.post("/api/host/public", json={"on": True}).json()["guests"]["public"]
    assert not public["on"] and public["address"] == ""
    assert public["enableLink"] == "https://login.tailscale.com/f/funnel?node=abc"
    assert not server_main.SETTINGS.public_link


def test_turning_guest_links_off_takes_the_public_address_down(client, monkeypatch):
    fake = FakeFunnel(monkeypatch)
    server_main.GUEST_DOOR["port"] = 51234
    client.post("/api/host/public", json={"on": True})
    answer = client.post("/api/host/guests", json={"enabled": False})
    assert answer.status_code == 200
    assert fake.off == 1
    assert not server_main.SETTINGS.public_link
    assert answer.json()["guests"]["public"]["address"] == ""


def test_turning_host_mode_off_takes_the_public_address_down(client, monkeypatch):
    fake = FakeFunnel(monkeypatch)
    monkeypatch.setattr(server_main, "_serve_host", _nothing)
    server_main.GUEST_DOOR["port"] = 51234
    client.post("/api/host/public", json={"on": True})
    client.post("/api/host", json={"on": False})
    assert fake.off == 1 and not server_main.SETTINGS.public_link


async def _nothing(*args, **kwargs):
    return None


def test_a_restart_moves_funnel_to_the_new_door(monkeypatch):
    fake = FakeFunnel(monkeypatch)
    monkeypatch.setattr(server_main, "_save_settings", lambda: None)
    server_main.SETTINGS.public_link = True
    server_main.SETTINGS.public_door_port = 4999
    server_main.GUEST_DOOR["port"] = 5000
    asyncio.run(server_main._public_again())
    assert fake.on == [(5000, 4999)]
    assert server_main.SETTINGS.public_door_port == 5000
    assert server_main._public_address() == "https://node7.tail1234.ts.net"


def test_nothing_is_turned_on_at_start_unless_the_switch_was(monkeypatch):
    fake = FakeFunnel(monkeypatch)
    server_main.GUEST_DOOR["port"] = 5000
    asyncio.run(server_main._public_again())
    assert fake.on == []
