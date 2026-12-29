"""A public https address for guest links, through Tailscale Funnel.

A guest link is only useful where the guest can open it, and a host on a
home network or a compute node has no address the internet can reach.
Tailscale Funnel gives the machine one, `https://<machine>.<tailnet>.ts.net`,
with a certificate and without a port opened in any firewall: tailscaled
holds the connection out to Tailscale's relays and hands each request to a
local port.

The local port Funnel is pointed at is the guest door (see
`server/run.py`), a loopback listener of its own that answers guest routes
and nothing else. The owner's sign-in, password and token are refused
there whatever is sent, so putting the door on the internet puts only what
a guest link already reaches there; the owner keeps using loopback or the
tailnet address as before.

Everything here runs the `tailscale` command, never the daemon's API, so
it works the same with the Mac app, a system tailscaled and a tailscaled
that a user without root runs in userspace mode on a cluster node (which
needs `--socket`, the `tailscale_socket` setting). `run` is a parameter so
tests can answer in its place.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

#: The https port Funnel serves on. Funnel offers 443, 8443 and 10000;
#: 443 is the one that needs no port in the address.
HTTPS_PORT = 443

#: Where the Mac's app keeps its command when `tailscale` is not on PATH.
MAC_APP = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"

#: How long one `tailscale` command may take. Turning Funnel on for the
#: first time can wait on the tailnet's admin to allow it, and that wait
#: is the person's, not this server's; it is cut short and reported.
TIMEOUT = 20

#: The only kind of link passed back from tailscale's own output: the page
#: on Tailscale's site where a tailnet's admin allows Funnel or HTTPS.
_ENABLE_LINK = re.compile(r"https://login\.tailscale\.com/f/[A-Za-z0-9_\-]+\?[A-Za-z0-9_=&\-.]+")

Runner = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


@dataclass
class Result:
    """What a change to Funnel came to."""

    ok: bool
    address: str = ""
    message: str = ""
    enable_link: str = ""

    def to_json(self) -> dict:
        return {"ok": self.ok, "address": self.address, "message": self.message,
                "enableLink": self.enable_link}


def command(socket_path: str = "") -> list[str] | None:
    """The `tailscale` command to run, with `--socket` when one is set, or
    None where there is none."""
    found = shutil.which("tailscale")
    if not found and sys.platform == "darwin" and Path(MAC_APP).is_file():
        found = MAC_APP
    if not found:
        return None
    return [found, *([f"--socket={socket_path}"] if socket_path else [])]


def _run(argv: list[str]) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=TIMEOUT)


def _ask(base: list[str], args: list[str], run: Runner) -> "subprocess.CompletedProcess[str] | str":
    """The command's result, or a sentence saying why it could not run."""
    try:
        return run([*base, *args])
    except subprocess.TimeoutExpired:
        return "Tailscale did not answer in time."
    except OSError as error:
        return f"Tailscale could not be run: {error.strerror or error}."


def public_name(base: list[str], run: Runner = _run) -> tuple[str, str]:
    """This machine's tailnet name, such as `node7.tail1234.ts.net`, and an
    empty message; or no name and the reason."""
    answer = _ask(base, ["status", "--json"], run)
    if isinstance(answer, str):
        return "", answer
    try:
        status = json.loads(answer.stdout or "{}")
    except ValueError:
        return "", "Tailscale's status could not be read. Is tailscaled running?"
    state = status.get("BackendState", "")
    if state and state != "Running":
        return "", f"Tailscale is not connected here (it says {state}). Run `tailscale up` first."
    name = ((status.get("Self") or {}).get("DNSName") or "").rstrip(".")
    if not name:
        return "", "Tailscale gave this machine no name. Turn on MagicDNS for the tailnet."
    return name, ""


def _served(base: list[str], run: Runner) -> dict | None:
    answer = _ask(base, ["serve", "status", "--json"], run)
    if isinstance(answer, str) or answer.returncode != 0:
        return None
    try:
        return json.loads(answer.stdout or "{}") or {}
    except ValueError:
        return None


def serving_other(config: dict | None, name: str, door_port: int, previous_port: int = 0) -> str:
    """What else this machine's tailscale serves on the https port, if it
    serves something there other than the guest door; empty otherwise.
    ResearchTex does not take over a port somebody set up for something
    else. `previous_port` is the door this install pointed Funnel at last
    time, whose port was the system's choice and is gone after a restart;
    moving Funnel off it is not taking anybody's port."""
    if not config:
        return ""
    web = (config.get("Web") or {}).get(f"{name}:{HTTPS_PORT}") or {}
    handlers = web.get("Handlers") or {}
    ours = {f"{scheme}127.0.0.1:{port}" for port in {door_port, previous_port} if port
            for scheme in ("http://", "")}
    for mount, handler in handlers.items():
        target = (handler or {}).get("Proxy", "")
        if mount != "/" or target.rstrip("/") not in ours:
            return target or (handler or {}).get("Path", "") or mount
    if not handlers and str(HTTPS_PORT) in (config.get("TCP") or {}):
        tcp = (config.get("TCP") or {}).get(str(HTTPS_PORT)) or {}
        if tcp.get("TCPForward"):
            return tcp["TCPForward"]
    return ""


def turn_on(base: list[str], door_port: int, previous_port: int = 0, run: Runner = _run) -> Result:
    """Point Funnel's https port at the guest door, in the background so it
    outlives this command. Safe to repeat: the start-up does, because the
    door's port is new each time the server starts."""
    name, why = public_name(base, run)
    if not name:
        return Result(False, message=why)
    other = serving_other(_served(base, run), name, door_port, previous_port)
    if other:
        return Result(False, message=(
            f"Tailscale here already serves something else at https://{name} ({other}). "
            "Turn that off first, or leave this switch off."))
    answer = _ask(base, ["funnel", "--bg", f"--https={HTTPS_PORT}",
                         f"http://127.0.0.1:{door_port}"], run)
    if isinstance(answer, str):
        said = answer
        link = ""
    else:
        said = f"{answer.stdout}\n{answer.stderr}"
        link_match = _ENABLE_LINK.search(said)
        link = link_match.group(0) if link_match else ""
        if answer.returncode == 0 and not link:
            return Result(True, address=f"https://{name}")
    if link:
        return Result(False, enable_link=link, message=(
            "Funnel is not allowed for this machine yet. Allow it on Tailscale's page, "
            "then turn this on again."))
    detail = " ".join(said.split())[:300]
    return Result(False, message=f"Tailscale would not turn Funnel on: {detail}" if detail
                  else "Tailscale would not turn Funnel on.")


def turn_off(base: list[str], run: Runner = _run) -> Result:
    """Stop serving the https port on the internet."""
    answer = _ask(base, ["funnel", f"--https={HTTPS_PORT}", "off"], run)
    if isinstance(answer, str):
        return Result(False, message=answer)
    if answer.returncode != 0:
        said = " ".join(f"{answer.stdout} {answer.stderr}".split())
        # Nothing was being served: off is already true.
        if "not" in said.lower() and ("found" in said.lower() or "serving" in said.lower()):
            return Result(True)
        return Result(False, message=f"Tailscale would not turn Funnel off: {said[:300]}")
    return Result(True)
