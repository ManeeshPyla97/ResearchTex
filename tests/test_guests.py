"""Browser guest links, without a server: the records and the allowlist."""

import time

from nexttex import guests
from nexttex.history import History


PROJECT = "abc123"


def test_a_link_stores_only_its_fingerprint():
    token, record = guests.new_link(PROJECT, 7, "for Dana")
    assert token not in str(record)
    assert record["project"] == PROJECT
    assert record["label"] == "for Dana"
    assert guests.find_link([record], token) is record
    assert guests.find_link([record], token + "x") is None


def test_an_expired_link_opens_nothing():
    token, record = guests.new_link(PROJECT, 1)
    record["expires"] = time.time() - 1
    assert guests.find_link([record], token) is None


def test_a_link_lasts_no_longer_than_the_most_allowed():
    _, record = guests.new_link(PROJECT, 10_000)
    assert record["expires"] - record["created"] <= guests.MAX_DAYS * 86400 + 1


def test_a_guest_ends_with_its_link():
    _, link = guests.new_link(PROJECT, 1)
    token, guest = guests.new_guest(link, "Dana")
    assert guests.find_guest([guest], [link], token) is guest
    assert guests.find_guest([guest], [], token) is None
    assert not guests.still_valid([guest], [], guest)
    assert guests.prune_guests([guest], []) == []


def test_a_name_is_one_printable_line():
    assert guests.clean_name("  Dana\n\tWhite\x00 ") == "Dana White"
    assert guests.clean_name("\x07\x08") == ""
    assert len(guests.clean_name("x" * 500)) == guests.NAME_LIMIT


def test_the_listing_carries_no_hash():
    _, link = guests.new_link(PROJECT, 1)
    _, guest = guests.new_guest(link, "Dana")
    rows = guests.describe_links([link], [guest], PROJECT)
    assert rows[0]["guests"][0]["name"] == "Dana"
    assert "hash" not in str(rows)
    assert guests.describe_links([link], [guest], "another") == []


# --- what a guest may ask for ------------------------------------------------


def test_a_guest_reads_and_builds_its_own_project():
    for method, rest in [
        ("GET", "tree"), ("GET", "file"), ("GET", "pdf"), ("GET", "events"),
        ("GET", "history"), ("GET", "history/timeline"), ("POST", "compile"),
        ("POST", "open"), ("POST", "comments"), ("POST", "comments/t1/reply"),
        ("POST", "history/changes"), ("POST", "history/restore"), ("HEAD", "pdf"),
    ]:
        assert guests.allowed(method, f"/api/projects/{PROJECT}/{rest}", PROJECT), rest


def test_a_guest_is_refused_everything_else_in_its_project():
    for method, rest in [
        ("POST", "agent/ask"), ("POST", "scripts/run"), ("POST", "settings"),
        ("POST", "collab/invite"), ("POST", "git/push"), ("PUT", "file"),
        ("DELETE", "file"), ("POST", "upload"), ("POST", "file/new"),
        ("DELETE", "comments/t1"), ("GET", "download"), ("GET", "history/export"),
        ("DELETE", "history"), ("POST", "shell-escape"), ("GET", "guest-links"),
        ("POST", "guest-links"), ("GET", "agent/transcript"), ("GET", "context"),
        ("POST", "comments/t1/reply/x"),
    ]:
        assert not guests.allowed(method, f"/api/projects/{PROJECT}/{rest}", PROJECT), rest


def test_a_guest_is_refused_every_other_project():
    assert not guests.allowed("GET", "/api/projects/other/tree", PROJECT)
    assert not guests.socket_allowed("/api/projects/other/sync/text/f1", PROJECT)
    assert guests.socket_allowed(f"/api/projects/{PROJECT}/sync/text/f1", PROJECT)


def test_a_guest_is_refused_the_install():
    for method, path in [
        ("GET", "/api/projects"), ("GET", "/api/auth"), ("GET", "/api/instance"),
        ("POST", "/api/update"), ("GET", "/api/browse"), ("GET", "/api/host"),
        ("POST", "/api/auth/password"), ("GET", "/api/agent/status"),
    ]:
        assert not guests.allowed(method, path, PROJECT), path


def test_a_guest_names_no_dot_folder():
    assert guests.path_allowed("main.tex")
    assert guests.path_allowed("chapters/two.tex")
    for refused in (".nexttex/transcript.jsonl", ".git/config", "a/.hidden/b.tex",
                    ".latexmkrc", "chapters\\..\\.git\\config"):
        assert not guests.path_allowed(refused), refused


def test_the_interface_itself_is_readable():
    assert guests.allowed("GET", "/", PROJECT)
    assert guests.allowed("GET", "/assets/index.js", PROJECT)
    assert not guests.allowed("POST", "/", PROJECT)


# --- whose version ------------------------------------------------------------


def test_versions_by_two_guests_are_never_one(tmp_path):
    history = History(tmp_path / "history")
    history.record("main.tex", "one", by="guest", who="Dana")
    history.record("main.tex", "two", by="guest", who="Lee")
    history.record("main.tex", "three", by="guest", who="Lee")
    versions = history.versions("main.tex")
    assert [(v.who, v.by) for v in versions] == [("Dana", "guest"), ("Lee", "guest")]


# --- a label across the project ----------------------------------------------


def test_a_project_label_names_every_file_s_newest_version(tmp_path):
    history = History(tmp_path / "history")
    history.record("main.tex", "one")
    history.record("main.tex", "two", op="edit", source="x")
    history.record("refs.bib", "@book{a}")
    history.record("chapter.tex", "old")
    history.set_label("chapter.tex", history.versions("chapter.tex")[-1].sha, "Draft")
    history.record("gone.tex", "here")
    history.record("gone.tex", "", op="delete")

    named, kept = history.label_newest("Sent to advisor")

    assert (named, kept) == (2, 1)
    assert history.versions("main.tex")[-1].label == "Sent to advisor"
    assert history.versions("refs.bib")[-1].label == "Sent to advisor"
    # An existing name is not overwritten, and a deletion is not named.
    assert history.versions("chapter.tex")[-1].label == "Draft"
    assert history.versions("gone.tex")[-1].label is None


def test_a_project_label_passes_over_files_no_longer_there(tmp_path):
    history = History(tmp_path / "history")
    history.record("main.tex", "one")
    history.record("moved.tex", "two")
    named, _ = history.label_newest("Sent", keep=lambda path: path == "main.tex")
    assert named == 1
    assert history.versions("moved.tex")[-1].label is None
