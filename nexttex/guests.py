"""Somebody editing one project from a browser, with no install of their own.

Collaboration in ResearchTex is between installs: a peer is a key, and the
person behind it has run the installer. That leaves out the reader who
should not have to install anything to correct a paragraph, which is most
advisors. A guest link is for them, and it is meant for an always-on host,
never a writer's own laptop (see `docs/design.md`, "A guest in a browser").

Three things, kept apart for the same reason `auth.py` keeps the instance
token and a browser's session apart:

**A link** is a long random token bound to one project, with an expiry.
Only its sha256 is stored. It is what the owner copies and sends; on its
own it opens nothing but the page that asks for a name.

**A guest** is minted when somebody opens a link and gives a name. It is a
session of its own, in a cookie of its own, holding the project, the name
and the link it came from. Revoking a link ends every guest it minted.

**The allowlist** is what a guest may ask for, and everything else is
refused. The server has nearly two hundred routes and until now anybody let
in could use all of them; a default-deny list is the only shape that stays
true as routes are added, and `tests/api/test_guest_routes.py` calls every
route as a guest to hold it.
"""

from __future__ import annotations

import re
import secrets
import time

from nexttex import auth

#: The cookie a guest's browser holds. Not the owner's cookie, so a guest
#: credential can never be mistaken for a session by `auth.find_session`,
#: and a browser that is both keeps both.
COOKIE = "nexttex_guest"

#: How long a link lasts when the owner does not say.
DEFAULT_DAYS = 30
#: The longest a link may be made for.
MAX_DAYS = 365
#: Links and guests are kept in the install's settings file; these bound it.
MAX_LINKS = 32
MAX_GUESTS = 64
#: A guest's name, as it appears on a cursor and in History.
NAME_LIMIT = 60
#: A link's note, so the owner can tell two links apart.
LABEL_LIMIT = 80

#: The project id in a path, as the server writes them.
_ID = r"[A-Za-z0-9_-]+"


def _now() -> float:
    return time.time()


def clean_name(name: str) -> str:
    """A name fit for a cursor: printable, one line, collapsed, bounded.

    Empty when nothing usable is left, which the join route refuses: a
    guest with no name would be an anonymous hand in the History.
    """
    printable = "".join(ch if ch.isprintable() else " " for ch in name or "")
    return " ".join(printable.split())[:NAME_LIMIT]


def new_link(project_id: str, days: float = DEFAULT_DAYS, label: str = "") -> tuple[str, dict]:
    """A fresh link token and the record to store beside it."""
    days = max(1 / 24, min(float(days or DEFAULT_DAYS), MAX_DAYS))
    token = secrets.token_urlsafe(32)
    now = _now()
    return token, {
        "id": secrets.token_hex(6),
        "hash": auth.token_fingerprint(token),
        "project": project_id,
        "created": now,
        "expires": now + days * 24 * 60 * 60,
        "label": clean_name(label)[:LABEL_LIMIT],
    }


def _live(record: dict, now: float) -> bool:
    return float(record.get("expires") or 0) > now


def find_link(links: list[dict], token: str) -> dict | None:
    """The live link behind `token`, if there is one."""
    if not token:
        return None
    fingerprint = auth.token_fingerprint(token)
    now = _now()
    for record in links:
        if auth.same_secret(str(record.get("hash", "")), fingerprint):
            return record if _live(record, now) else None
    return None


def new_guest(link: dict, name: str, label: str = "") -> tuple[str, dict]:
    """A guest session for somebody who opened `link` and gave `name`."""
    token = secrets.token_urlsafe(32)
    now = _now()
    return token, {
        "hash": auth.token_fingerprint(token),
        "id": secrets.token_hex(6),
        "link": link["id"],
        "project": link["project"],
        "name": clean_name(name),
        "created": now,
        "last_seen": now,
        "expires": float(link.get("expires") or now),
        "label": label[:LABEL_LIMIT],
    }


def find_guest(guests: list[dict], links: list[dict], token: str) -> dict | None:
    """The guest behind `token`, while it and the link it came from live.

    The link is looked up rather than trusted, so revoking a link ends its
    guests at their very next request, whatever is in their cookie.
    """
    if not token:
        return None
    fingerprint = auth.token_fingerprint(token)
    now = _now()
    for record in guests:
        if not auth.same_secret(str(record.get("hash", "")), fingerprint):
            continue
        if not _live(record, now):
            return None
        link = next((l for l in links if l.get("id") == record.get("link")), None)
        if link is None or not _live(link, now):
            return None
        return record
    return None


def still_valid(guests: list[dict], links: list[dict], guest: dict) -> bool:
    """Whether a guest found earlier is still let in: asked by the long
    connections, the event stream and the document sockets, which outlive
    the request that let them in."""
    now = _now()
    if guest not in guests or not _live(guest, now):
        return False
    return any(l.get("id") == guest.get("link") and _live(l, now) for l in links)


def prune_links(links: list[dict]) -> list[dict]:
    now = _now()
    live = [l for l in links if _live(l, now)]
    live.sort(key=lambda l: float(l.get("created") or 0), reverse=True)
    return live[:MAX_LINKS]


def prune_guests(guests: list[dict], links: list[dict]) -> list[dict]:
    """Drop expired guests and those whose link has gone, and cap the list."""
    now = _now()
    known = {l.get("id") for l in links if _live(l, now)}
    live = [g for g in guests if _live(g, now) and g.get("link") in known]
    live.sort(key=lambda g: float(g.get("last_seen") or 0), reverse=True)
    return live[:MAX_GUESTS]


def describe_links(links: list[dict], guests: list[dict], project_id: str) -> list[dict]:
    """One project's links as the People drawer shows them. No hashes."""
    now = _now()
    rows = []
    for link in sorted(links, key=lambda l: float(l.get("created") or 0), reverse=True):
        if link.get("project") != project_id or not _live(link, now):
            continue
        rows.append({
            "id": link.get("id"),
            "created": link.get("created"),
            "expires": link.get("expires"),
            "label": link.get("label", ""),
            "guests": [
                {"name": g.get("name", ""), "lastSeen": g.get("last_seen")}
                for g in guests
                if g.get("link") == link.get("id") and _live(g, now)
            ],
        })
    return rows


# ---------------------------------------------------------------------------
# What a guest may ask for

#: Under `/api/projects/{the guest's project}/`, by method. Reading the
#: project and its build, editing through the shared documents, compiling,
#: comments and suggested changes, and History (read, compare, Changes as
#: PDF, restore, name a version). Not here, and so refused: every other
#: project, the agent, scripts, the terminal of `shell-escape`, files made,
#: renamed, uploaded or deleted outside the editor, settings, sharing and
#: members, git, the trash, the papers library, downloads of the source, and
#: the audit export.
_PROJECT_ROUTES: dict[str, tuple[str, ...]] = {
    "GET": (
        r"tree", r"file", r"documents", r"events", r"pdf", r"log", r"lint",
        r"headings", r"symbols", r"words", r"references",
        r"synctex/forward", r"synctex/inverse", r"comments",
        r"history", r"history/blob", r"history/timeline", r"history/size",
        r"dictionary", r"grammar-ignored", r"first-page", r"figures", r"search",
    ),
    "POST": (
        r"open", r"compile", r"previews", r"flush",
        r"comments", r"comments/[A-Za-z0-9_-]+/(?:reply|resolve|accept)",
        r"history/changes", r"history/restore", r"history/label",
        r"history/label-project",
    ),
}

#: Outside any project: who the guest is, the spelling dictionaries the
#: editor fetches, and the browser's own error log.
_OTHER_ROUTES: dict[str, tuple[str, ...]] = {
    "GET": (r"/api/guest", r"/api/dictionaries", r"/api/dictionaries/[^/]+/[^/]+"),
    "POST": (r"/api/client-log",),
    "DELETE": (r"/api/guest",),
}

_PROJECT_PREFIX = re.compile(rf"^/api/projects/({_ID})/(.+)$")


def allowed(method: str, path: str, project_id: str) -> bool:
    """Whether a guest bound to `project_id` may make this request.

    The interface's own files, everything not under `/api/`, are allowed
    for reading: they are the same bundle anybody who can reach the port
    is already shown on the sign-in page, and the guest cannot use the app
    without them.
    """
    method = "GET" if method == "HEAD" else method.upper()
    if not path.startswith("/api/"):
        return method == "GET"
    found = _PROJECT_PREFIX.match(path)
    if found:
        if found.group(1) != project_id:
            return False
        rest = found.group(2).rstrip("/")
        return any(re.fullmatch(p, rest) for p in _PROJECT_ROUTES.get(method, ()))
    return any(re.fullmatch(p, path.rstrip("/")) for p in _OTHER_ROUTES.get(method, ()))


#: The query parameters that name a file in the project. A guest's request
#: carrying one is let through only when `path_allowed` says so.
PATH_PARAMS = frozenset({"path", "file", "source", "document"})


def path_allowed(relative: str) -> bool:
    """Whether a guest may name this file at all.

    The routes keep every path inside the project, and inside the project
    is not the same as the paper: `.nexttex/` holds the agent's
    conversation and context, and `.git/config` can hold a remote's
    credentials. A guest is kept out of every folder or file whose name
    starts with a dot.
    """
    parts = [part for part in relative.replace("\\", "/").split("/") if part not in ("", ".")]
    return not any(part.startswith(".") for part in parts)


def socket_allowed(path: str, project_id: str) -> bool:
    """A document socket, for the guest's own project only."""
    found = re.match(rf"^/api/projects/({_ID})/sync/.+$", path)
    return bool(found) and found.group(1) == project_id


#: What a guest's event stream carries. The agent's conversation, script
#: output and the papers library are the owner's; a build, the files, the
#: comments, History and who is here are what the editor needs.
EVENTS = frozenset({
    "compile_state", "compile_start", "compile_scheduled", "compile_done",
    "files_changed", "renamed", "previews_changed", "history_changed",
    "comments_changed", "collab_peers", "project_changed", "file_notice",
    "replaced", "root_lost", "trash_changed",
})
