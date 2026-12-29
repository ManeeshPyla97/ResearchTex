"""nexttex/funnel.py: what is asked of `tailscale`, and what its answers mean.

No tailscale runs here: every command goes to a stand-in that answers the
way the real one does, which is the whole of what the module depends on.
"""

import json
import subprocess

from nexttex import funnel

BASE = ["tailscale"]
NAME = "node7.tail1234.ts.net"


def status(state="Running", name=NAME + "."):
    return json.dumps({"BackendState": state, "Self": {"DNSName": name}})


class Tailscale:
    """Answers by the command's first words; records every command."""

    def __init__(self, **answers):
        self.answers = answers
        self.asked: list[list[str]] = []

    def __call__(self, argv):
        self.asked.append(argv)
        words = argv[1:]
        key = "_".join(w for w in words[:2] if not w.startswith("-"))
        answer = self.answers.get(key, (0, "", ""))
        if isinstance(answer, Exception):
            raise answer
        code, out, err = answer
        return subprocess.CompletedProcess(argv, code, out, err)


def test_turning_on_points_funnel_at_the_door_and_gives_the_address():
    ts = Tailscale(status=(0, status(), ""), serve_status=(0, "{}", ""))
    result = funnel.turn_on(BASE, 51234, run=ts)
    assert result.ok and result.address == f"https://{NAME}"
    assert ["tailscale", "funnel", "--bg", "--https=443", "http://127.0.0.1:51234"] in ts.asked


def test_a_socket_setting_is_passed_to_every_command(monkeypatch):
    monkeypatch.setattr(funnel.shutil, "which", lambda name: "/usr/bin/tailscale")
    assert funnel.command("/home/me/.tailscale/sock") == [
        "/usr/bin/tailscale", "--socket=/home/me/.tailscale/sock"]
    assert funnel.command("") == ["/usr/bin/tailscale"]


def test_no_tailscale_is_no_command(monkeypatch):
    monkeypatch.setattr(funnel.shutil, "which", lambda name: None)
    monkeypatch.setattr(funnel.sys, "platform", "linux")
    assert funnel.command("") is None


def test_not_connected_says_so_and_turns_nothing_on():
    ts = Tailscale(status=(0, status(state="NeedsLogin"), ""))
    result = funnel.turn_on(BASE, 5000, run=ts)
    assert not result.ok and "tailscale up" in result.message
    assert not any("funnel" in argv for argv in ts.asked)


def test_no_magicdns_name_says_so():
    ts = Tailscale(status=(0, status(name=""), ""))
    assert "MagicDNS" in funnel.turn_on(BASE, 5000, run=ts).message


def test_something_else_on_the_https_port_is_left_alone():
    served = {"TCP": {"443": {"HTTPS": True}},
              "Web": {f"{NAME}:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}}}
    ts = Tailscale(status=(0, status(), ""), serve_status=(0, json.dumps(served), ""))
    result = funnel.turn_on(BASE, 5000, run=ts)
    assert not result.ok and "127.0.0.1:3000" in result.message
    assert not any(argv[1] == "funnel" for argv in ts.asked)


def test_our_own_earlier_door_is_not_something_else():
    # The same port as this run: turning on again is repeating ourselves.
    served = {"Web": {f"{NAME}:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:5000"}}}}}
    assert funnel.serving_other(served, NAME, 5000) == ""


def test_an_earlier_run_s_door_is_ours_to_move_and_no_other_port_is():
    # The door's port is new each start, so after a restart Funnel still
    # points at the last one. That is ours to move; a port nobody told us
    # was ours is somebody else's.
    served = {"Web": {f"{NAME}:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:4999"}}}}}
    assert funnel.serving_other(served, NAME, 5000, previous_port=4999) == ""
    assert funnel.serving_other(served, NAME, 5000) == "http://127.0.0.1:4999"


def test_funnel_not_allowed_yet_gives_tailscale_s_page_and_no_other_link():
    said = ("Funnel is not enabled on your tailnet.\nTo enable, visit:\n\n"
            "         https://login.tailscale.com/f/funnel?node=abc123\n\n"
            "See also https://example.com/elsewhere")
    ts = Tailscale(status=(0, status(), ""), serve_status=(0, "{}", ""), funnel=(1, said, ""))
    result = funnel.turn_on(BASE, 5000, run=ts)
    assert not result.ok
    assert result.enable_link == "https://login.tailscale.com/f/funnel?node=abc123"
    assert "example.com" not in result.message + result.enable_link


def test_a_wait_that_runs_out_is_reported():
    ts = Tailscale(status=(0, status(), ""), serve_status=(0, "{}", ""),
                   funnel=subprocess.TimeoutExpired("tailscale", 20))
    result = funnel.turn_on(BASE, 5000, run=ts)
    assert not result.ok and "in time" in result.message


def test_turning_off_asks_for_the_https_port_off():
    ts = Tailscale()
    assert funnel.turn_off(BASE, run=ts).ok
    assert ts.asked == [["tailscale", "funnel", "--https=443", "off"]]


def test_turning_off_what_was_not_on_is_fine():
    ts = Tailscale(funnel=(1, "", "error: failed to remove web serve: handler does not exist; not found"))
    assert funnel.turn_off(BASE, run=ts).ok
