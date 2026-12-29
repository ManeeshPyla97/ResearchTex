"""Instance configuration: where ResearchTex listens and what it can find.

Resolved once at startup and never re-read, so a running server has a fixed
idea of its own environment. In particular the LaTeX engine is located here
rather than looked up on each compile: under `systemd --user` the PATH is
minimal and a TeX Live installed in the user's home is invisible, and the
failure that produces is far easier to understand at startup than on the
first keystroke of the first document.
"""

from __future__ import annotations

import hashlib
import json
import sys
import os
import secrets
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .atomic import write_atomically
from .paths import instance_name, state_home
# Re-exported: these lived here until the installer needed them on a bare
# interpreter, before there is a virtual environment.  See nexttex/tools.py.
from .tools import (  # noqa: F401
    TEX_HINTS,
    TOOLS,
    ensure_tex_on_path,
    missing_tools,
    required_missing,
)

CONFIG_FILE = "config.json"
DEFAULT_PORT = 8450


def default_port() -> int:
    """The port a fresh install listens on.

    A named instance never defaults to the main install's port: two ResearchTex
    on one machine that both start on 8450 means the second simply refuses
    to start, with a message about a port rather than about the thing the
    person was actually doing.  Derived from the name so it is the same
    every time, and so two named instances do not collide either.
    """
    name = instance_name()
    if not name:
        return DEFAULT_PORT
    digest = hashlib.blake2b(name.encode(), digest_size=2).digest()
    return DEFAULT_PORT + 1 + int.from_bytes(digest, "big") % 40


# Model ids the model menu used to offer, and the id that took each one's
# row.  "The most careful" was Opus 5 until Opus 5.5 (24 September 2026).
RETIRED_MODELS = {"claude-opus-5": "claude-opus-5-5"}


@dataclass
class Settings:
    port: int = field(default_factory=default_port)
    # Bind addresses. Plain HTTP is only ever offered on loopback; anything
    # reachable from another machine gets TLS.
    localhost: bool = True
    tailscale: bool = False
    lan_host: str = ""
    certfile: str = ""
    keyfile: str = ""
    token: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    model: str = ""
    # Which writing agent, if any: "claude", "openai" or "none".  The
    # config file is already chmod 600 because it holds the access token,
    # which is what makes it the right place for an API key too.
    provider: str = "claude"
    openai_key: str = ""
    # Where the OpenAI provider sends its requests.  Empty is OpenAI
    # itself; a local server that speaks the same protocol, Ollama at
    # http://localhost:11434/v1, LM Studio at http://localhost:1234/v1,
    # vLLM, is a URL here and no key, and with it the sentence "nothing
    # leaves this machine" holds with an agent running.
    openai_base_url: str = ""
    # How a browser gets in.  The token above is still the recovery path and
    # the way a script authenticates; these are what a person uses.  See
    # nexttex/auth.py for why they are separate.
    password_hash: str = ""
    password_salt: str = ""
    # One record per signed-in browser: a sha256 of its session token, when
    # it was minted, when it was last used, and a name for the row.
    sessions: list = field(default_factory=list)
    # Browser guest links, each bound to one project, and the guests who
    # opened one and gave a name. Hashes only, as for `sessions`; see
    # nexttex/guests.py. Off unless `guest_links_enabled`, because a guest
    # link belongs on an always-on host and never on a writer's laptop: a
    # .tex file can read whatever the server's user can read.
    guest_links_enabled: bool = False
    guest_links: list = field(default_factory=list)
    guests: list = field(default_factory=list)
    # What the host does with a guest's work in git: "off", "commit" a
    # minute after a guest stops typing, with the guest as co-author, or
    # "push" as well. One machine should push a branch, so this is off.
    guest_commits: str = "off"
    # The address a guest link is written with, such as the host's public
    # https name. Empty is whatever address the owner reached it by.
    guest_base_url: str = ""
    # Whether guest links are served at a public https address through
    # Tailscale Funnel (nexttex/funnel.py). Only ever turned on by the
    # person's own switch in Settings.
    public_link: bool = False
    # The tailscaled socket, for a tailscaled run without root in userspace
    # mode, as on a cluster node; empty is the system's own.
    tailscale_socket: str = ""
    # The guest door's port Funnel was last pointed at, so a restart, which
    # gives the door a new port, may move Funnel off the old one.
    public_door_port: int = 0
    # What collaborators see beside this peer's cursor and versions.  Asked
    # for on the same screen as the password, because that is the one moment
    # a person is already telling ResearchTex who they are.
    display_name: str = ""
    # Whether latexmk may read a `latexmkrc` out of the project directory.
    # Off, because that file is arbitrary Perl and a project is not always
    # the writer's own work: it can be cloned, it can come from a template,
    # and it can arrive from a collaborator.  On for anyone whose own
    # projects genuinely need one, which is a real thing to need.
    #
    # It lives here, in the install's own settings, and deliberately not in
    # `nexttex.toml`: that file is inside the project, so a project could
    # otherwise arrive carrying permission to run its own code.
    latexmk_rc: bool = False
    # The projects, by id, this machine has allowed to build with
    # `-shell-escape`.  The same reasoning as `latexmk_rc`, one step
    # further: `nexttex.toml` may *ask* for shell escape, since minted and
    # pythontex genuinely need it, and the answer lives here, where a
    # project cannot bring it along.  A list rather than a switch because
    # the answer is about one project, not about every project that will
    # ever be opened.
    shell_escape_allowed: list = field(default_factory=list)
    # The directory of the TeX the installer was told to use, written by it
    # after installing that TeX, and read by `recorded_tex_dir` ahead of the
    # fixed list of places TeX usually lands. Empty, the list decides.
    tex: str = ""
    # The always-on host (server/collab/host.py). `host` is the switch;
    # `host_secret` is the half of the pairing code a writer proves; the
    # keys that have proved it, with the names they gave, are
    # `host_paired`; and `host_root` is where kept projects go, empty for
    # a folder under the install's state directory.
    host: bool = False
    host_secret: str = ""
    host_paired: list = field(default_factory=list)
    host_root: str = ""
    # The other side: the hosts this install has paired with, each with the
    # key its connection proved, the name it gave, its address and secret.
    hosts: list = field(default_factory=list)
    # Where the Claude CLI summarizes a conversation, as a percentage of
    # the model's window. The CLI's own point is a nearly full window,
    # which at a million tokens let one conversation reach 736,000 and
    # read most of them back at every step.
    compact_percent: int = 60
    # The address reference lookups give Crossref and OpenAlex, which put
    # a request that names one in a faster, less rate-limited pool. Empty
    # unless the writer gives one: it is never guessed from git or the
    # sign-in, since it goes to services outside this machine.
    # `NEXTTEX_CONTACT` wins over it.
    contact_email: str = ""

    def kept_root(self) -> Path:
        """Where a host keeps the projects its writers share with it."""
        return Path(self.host_root).expanduser() if self.host_root else state_home() / "host"

    @classmethod
    def path(cls) -> Path:
        return state_home() / CONFIG_FILE

    @classmethod
    def load(cls) -> "Settings":
        path = cls.path()
        if not path.exists():
            settings = cls()
            try:
                settings.save()
            except OSError:
                pass      # unwritable state directory: run anyway, in memory
            return settings
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            # A settings file that cannot be read used to be replaced by a
            # fresh one on every start -- a new token each time, so every
            # saved link and every open tab stopped working with nothing
            # said about why.  Keep the broken file, say so once, and write
            # a replacement that then stays put.
            broken = path.with_name(path.name + ".broken")
            try:
                path.replace(broken)
            except OSError:
                pass
            else:
                print(
                    f"  Settings file could not be read; kept as {broken.name}.\n"
                    "  A new access token has been generated, so any saved "
                    "ResearchTex link will need the new one.",
                    file=sys.stderr,
                )
            settings = cls()
            try:
                settings.save()
            except OSError:
                pass      # unwritable state directory: run anyway, in memory
            return settings
        known = {f for f in cls.__dataclass_fields__}
        settings = cls(**{k: v for k, v in data.items() if k in known})
        # A model the menu no longer offers, carried to the one that took
        # its row, so the menu still shows the writer's choice as chosen.
        settings.model = RETIRED_MODELS.get(settings.model, settings.model)
        return settings

    def save(self) -> None:
        # Through `write_atomically`, for the reason its own docstring gives:
        # it chmods the temp file *before* the rename, and this did it after.
        # This file holds the access token, the OpenAI key and a fingerprint
        # of every signed-in session, and it was spending the gap between two
        # statements at whatever the process umask allows -- 0644 on most
        # machines -- in a directory other users can read.
        path = self.path()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_atomically(path, json.dumps(asdict(self), indent=2), mode=0o600)
