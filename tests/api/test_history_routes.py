"""Reading and putting back an earlier version, and labelling one.

These are the routes the history panel is made of, and the only ones that
write a file from something other than what the writer typed.  The rule
they defend is that going back is never destructive: a restore is a new
version on top, so the state you restored *from* is still there to return
to if the restore was a mistake.
"""

import json

import pytest


def save(client, project_id: str, text: str, origin: str = "tab-a") -> None:
    # The origin matters: an editing burst from one window collapses into a
    # single version on purpose, so two saves meant to be two versions have
    # to come from two windows -- which is also the only way a writer gets
    # two versions a second apart in earnest.
    client.put(f"/api/projects/{project_id}/file",
               json={"path": "main.tex", "text": text, "compile": False,
                     "origin": origin})


def versions(client, project_id: str) -> list[dict]:
    """Newest first, the way the panel reads them."""
    return client.get(f"/api/projects/{project_id}/history",
                      params={"path": "main.tex"}).json()["versions"]


def text_of(client, project_id: str, sha: str) -> str:
    return client.get(f"/api/projects/{project_id}/history/blob",
                      params={"path": "main.tex", "sha": sha}).json()["text"]


def version_saying(client, project_id: str, text: str) -> dict:
    """Picked by what it says rather than by position.  The oldest version
    of a file is not the writer's first save -- it is the `create` entry
    holding what the file said before ResearchTex ever opened it."""
    for version in versions(client, project_id):
        if text_of(client, project_id, version["sha"]) == text:
            return version
    raise AssertionError(f"no version says {text!r}")


def test_restoring_puts_the_old_text_back(client, opened, project_dir):
    save(client, opened["id"], "the first draft", origin="tab-a")
    save(client, opened["id"], "a rewrite that went badly", origin="tab-b")
    first = version_saying(client, opened["id"], "the first draft")

    answer = client.post(f"/api/projects/{opened['id']}/history/restore",
                         json={"path": "main.tex", "sha": first["sha"]})
    assert answer.status_code == 200
    assert (project_dir / "main.tex").read_text(encoding="utf-8") == "the first draft"


def test_a_restore_is_a_new_version_rather_than_an_erasure(client, opened):
    """The whole promise of the panel: restoring the wrong version is
    itself undoable, because what you restored from is still there."""
    save(client, opened["id"], "the first draft", origin="tab-a")
    save(client, opened["id"], "a rewrite that went badly", origin="tab-b")
    first = version_saying(client, opened["id"], "the first draft")
    client.post(f"/api/projects/{opened['id']}/history/restore",
                json={"path": "main.tex", "sha": first["sha"]})

    after = versions(client, opened["id"])
    assert after[0]["op"] == "restore"
    texts = [text_of(client, opened["id"], v["sha"]) for v in after]
    assert "a rewrite that went badly" in texts


def test_restoring_something_no_longer_stored_is_a_404(client, opened):
    save(client, opened["id"], "anything")
    answer = client.post(f"/api/projects/{opened['id']}/history/restore",
                         json={"path": "main.tex", "sha": "0" * 64})
    assert answer.status_code == 404


def test_a_restore_cannot_reach_outside_the_project(client, opened):
    save(client, opened["id"], "anything")
    sha = versions(client, opened["id"])[-1]["sha"]
    answer = client.post(f"/api/projects/{opened['id']}/history/restore",
                         json={"path": "../escaped.tex", "sha": sha})
    assert answer.status_code in (400, 403)


def test_a_label_is_set_and_comes_back_with_the_version(client, opened):
    save(client, opened["id"], "the version that went to the committee")
    sha = versions(client, opened["id"])[0]["sha"]
    assert client.post(f"/api/projects/{opened['id']}/history/label",
                       json={"path": "main.tex", "sha": sha,
                             "label": "sent to the committee"}).status_code == 200
    assert versions(client, opened["id"])[0]["label"] == "sent to the committee"


def test_an_empty_label_clears_it(client, opened):
    save(client, opened["id"], "text")
    sha = versions(client, opened["id"])[0]["sha"]
    client.post(f"/api/projects/{opened['id']}/history/label",
                json={"path": "main.tex", "sha": sha, "label": "a name"})
    client.post(f"/api/projects/{opened['id']}/history/label",
                json={"path": "main.tex", "sha": sha, "label": "   "})
    assert not versions(client, opened["id"])[0]["label"]


def test_labelling_a_version_that_is_not_there_is_a_404(client, opened):
    answer = client.post(f"/api/projects/{opened['id']}/history/label",
                         json={"path": "main.tex", "sha": "0" * 64, "label": "x"})
    assert answer.status_code == 404


def test_the_timeline_covers_every_file_newest_first(client, opened):
    save(client, opened["id"], "a change to the main file")
    client.put(f"/api/projects/{opened['id']}/file",
               json={"path": "references.bib", "text": "@book{a, title={T}}\n",
                     "compile": False})

    body = client.get(f"/api/projects/{opened['id']}/history/timeline").json()
    paths = [item["path"] for item in body["versions"]]
    assert "main.tex" in paths and "references.bib" in paths
    stamps = [item["at"] for item in body["versions"]]
    assert stamps == sorted(stamps, reverse=True)


@pytest.mark.parametrize("limit", [-5, 0, 10_000])
def test_the_timeline_limit_is_clamped_rather_than_trusted(client, opened, limit):
    save(client, opened["id"], "one change")
    answer = client.get(f"/api/projects/{opened['id']}/history/timeline",
                        params={"limit": limit})
    assert answer.status_code == 200
    assert len(answer.json()["versions"]) >= 1


def test_a_replaced_figure_is_recoverable(client, opened, project_dir):
    """Uploading over a figure destroyed the previous one outright.  The
    route recorded a version by reading the file as UTF-8 and swallowing
    the UnicodeDecodeError, so a PNG -- which is most of what anybody
    uploads -- got no version, no trash entry, and no warning."""
    figure = project_dir / "figures" / "plot.png"
    figure.parent.mkdir(parents=True, exist_ok=True)
    original = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4
    figure.write_bytes(original)

    answer = client.post(
        f"/api/projects/{opened['id']}/upload",
        data={"directory": "figures"},
        files=[("files", ("plot.png", b"\x89PNG a different figure entirely",
                          "image/png"))],
    )
    assert answer.status_code == 200
    assert figure.read_bytes() != original

    versions = client.get(f"/api/projects/{opened['id']}/history",
                          params={"path": "figures/plot.png"}).json()["versions"]
    assert versions, "the figure that was replaced has no history at all"
    assert versions[-1]["bytes"] == len(original)


def test_restoring_a_figure_gives_back_the_bytes_not_a_decoding_of_them(
    client, opened, project_dir
):
    """`content()` decodes with errors="replace", which is right for
    showing an old draft and turns every invalid byte of a PNG into U+FFFD.
    A restore that went through it handed back a corrupt image."""
    figure = project_dir / "figures" / "plot.png"
    figure.parent.mkdir(parents=True, exist_ok=True)
    original = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4
    figure.write_bytes(original)
    client.post(
        f"/api/projects/{opened['id']}/upload",
        data={"directory": "figures"},
        files=[("files", ("plot.png", b"a different figure", "image/png"))],
    )
    versions = client.get(f"/api/projects/{opened['id']}/history",
                          params={"path": "figures/plot.png"}).json()["versions"]
    old = versions[-1]

    assert client.post(f"/api/projects/{opened['id']}/history/restore",
                       json={"path": "figures/plot.png",
                             "sha": old["sha"]}).status_code == 200
    assert figure.read_bytes() == original


def test_two_uploads_of_one_figure_in_a_minute_leave_two_versions(
    client, opened, project_dir
):
    """The re-export loop: export a plot, notice the axes are wrong, export
    again.  Both uploads are "you", both land inside the 90-second window
    an editing burst collapses over -- so the second replacement swallowed
    the first version and took the original figure with it, which is the
    one version the whole feature exists to keep."""
    figure = project_dir / "figures" / "plot.png"
    figure.parent.mkdir(parents=True, exist_ok=True)
    figure.write_bytes(b"\x89PNG the original")

    for body in (b"\x89PNG the second export", b"\x89PNG the third export"):
        client.post(
            f"/api/projects/{opened['id']}/upload",
            data={"directory": "figures"},
            files=[("files", ("plot.png", body, "image/png"))],
        )

    versions = client.get(f"/api/projects/{opened['id']}/history",
                          params={"path": "figures/plot.png"}).json()["versions"]
    kept = [
        client.get(f"/api/projects/{opened['id']}/history/blob",
                   params={"path": "figures/plot.png", "sha": v["sha"]})
        for v in versions
    ]
    assert len(versions) == 2, f"{len(versions)} version(s); the original was eaten"


def upload(client, project_id, name, body, *, policy=None, directory="figures"):
    data = {"directory": directory}
    if policy is not None:
        data["policy"] = json.dumps(policy)
    return client.post(
        f"/api/projects/{project_id}/upload",
        data=data,
        files=[("files", (name, body, "image/png"))],
    ).json()


def test_keeping_both_writes_the_name_the_chooser_promised(client, opened, project_dir):
    """The popover tells the writer "the new one comes in as plot (2).png"
    before anything is written, so the server has to actually call it that.
    One naming rule, shared with the trash, is how that stays true."""
    (project_dir / "figures").mkdir(parents=True, exist_ok=True)
    (project_dir / "figures" / "plot.png").write_bytes(b"the original")

    body = upload(client, opened["id"], "plot.png", b"the new one",
                  policy={"plot.png": "keep-both"})
    assert body["results"][0]["outcome"] == "renamed"
    assert body["results"][0]["renamedTo"] == "plot (2).png"
    assert (project_dir / "figures" / "plot (2).png").read_bytes() == b"the new one"
    assert (project_dir / "figures" / "plot.png").read_bytes() == b"the original"


def test_skipping_writes_nothing_at_all(client, opened, project_dir):
    (project_dir / "figures").mkdir(parents=True, exist_ok=True)
    (project_dir / "figures" / "plot.png").write_bytes(b"the original")

    body = upload(client, opened["id"], "plot.png", b"ignored",
                  policy={"plot.png": "skip"})
    assert body["results"][0]["outcome"] == "skipped"
    assert body["written"] == []
    assert (project_dir / "figures" / "plot.png").read_bytes() == b"the original"


def test_an_unlisted_file_replaces_because_that_is_what_a_drop_has_always_done(
    client, opened, project_dir
):
    (project_dir / "figures").mkdir(parents=True, exist_ok=True)
    (project_dir / "figures" / "plot.png").write_bytes(b"the original")
    body = upload(client, opened["id"], "plot.png", b"the new one", policy={})
    assert body["results"][0]["outcome"] == "replaced"
    assert (project_dir / "figures" / "plot.png").read_bytes() == b"the new one"


def test_a_nonsense_policy_is_ignored_rather_than_fatal(client, opened, project_dir):
    (project_dir / "figures").mkdir(parents=True, exist_ok=True)
    answer = client.post(
        f"/api/projects/{opened['id']}/upload",
        data={"directory": "figures", "policy": "{not json"},
        files=[("files", ("plot.png", b"x", "image/png"))],
    )
    assert answer.status_code == 200


def test_an_upload_cannot_climb_out_of_the_project(client, opened, project_dir):
    answer = client.post(
        f"/api/projects/{opened['id']}/upload",
        data={"directory": "figures"},
        files=[("files", ("../../escaped.png", b"x", "image/png"))],
    )
    assert answer.status_code == 200
    assert not (project_dir.parent / "escaped.png").exists()
    assert (project_dir / "figures" / "escaped.png").exists()


def test_a_figures_old_version_can_be_fetched_as_the_bytes_it_was(
    client, opened, project_dir
):
    """A figure's history is unreachable through the text form: `content`
    decodes with errors="replace", so an old PNG comes back as a string of
    replacement characters.  The panel's thumbnails need the real bytes."""
    # The bytes are what this route is for.  The *type* is deliberately not
    # the file's own any more: see the content-disposition assertion below.
    figure = project_dir / "figures" / "plot.png"
    figure.parent.mkdir(parents=True, exist_ok=True)
    original = b"\x89PNG\r\n\x1a\n" + bytes(range(256))
    figure.write_bytes(original)
    upload(client, opened["id"], "plot.png", b"\x89PNG the new one")

    old = client.get(f"/api/projects/{opened['id']}/history",
                     params={"path": "figures/plot.png"}).json()["versions"][-1]
    answer = client.get(f"/api/projects/{opened['id']}/history/blob",
                        params={"path": "figures/plot.png", "sha": old["sha"],
                                "raw": True})
    assert answer.status_code == 200
    assert answer.content == original
    # Served as opaque bytes and as an attachment, never as a guessed type
    # rendered inline.  A project file called `x.html` came back as
    # `text/html` on this app's own origin with the session cookie attached,
    # which is stored cross-site scripting from a file a template, a clone or
    # a collaborator can put in a project.  Checked in a real browser before
    # changing it: an `<img>` renders these bytes just as happily under
    # `application/octet-stream` and `attachment` as it did under `image/png`,
    # so the thumbnails this route exists for are unaffected.
    assert answer.headers["content-type"] == "application/octet-stream"
    assert answer.headers["content-disposition"].startswith("attachment")
    # A sha names one set of bytes for ever, so the panel fetches each
    # thumbnail once however often it is reopened.
    assert "immutable" in answer.headers["cache-control"]


def test_downloading_a_version_offers_it_under_the_files_own_name(client, opened,
                                                                  project_dir):
    figure = project_dir / "figures" / "plot.png"
    figure.parent.mkdir(parents=True, exist_ok=True)
    figure.write_bytes(b"\x89PNG the original")
    upload(client, opened["id"], "plot.png", b"\x89PNG the new one")

    old = client.get(f"/api/projects/{opened['id']}/history",
                     params={"path": "figures/plot.png"}).json()["versions"][-1]
    answer = client.get(f"/api/projects/{opened['id']}/history/blob",
                        params={"path": "figures/plot.png", "sha": old["sha"],
                                "download": True})
    assert 'attachment; filename="plot.png"' in answer.headers["content-disposition"]


def test_raw_will_not_serve_a_version_of_another_file(client, opened, project_dir):
    """A sha is not a capability: it only reads inside the file it belongs
    to, and that has to hold for the bytes form as well as the text one."""
    (project_dir / "secret.tex").write_text("confidential", encoding="utf-8")
    client.put(f"/api/projects/{opened['id']}/file",
               json={"path": "secret.tex", "text": "confidential and changed",
                     "compile": False})
    sha = client.get(f"/api/projects/{opened['id']}/history",
                     params={"path": "secret.tex"}).json()["versions"][0]["sha"]
    answer = client.get(f"/api/projects/{opened['id']}/history/blob",
                        params={"path": "main.tex", "sha": sha, "raw": True})
    assert answer.status_code == 404


# --- history keyed by the file's id --------------------------------------------
#
# Three keyspaces used to meet here: the path slug the history was filed
# under, the collaboration file id, and the trash entry id.  The history is
# keyed by the file id now, so a file keeps its past through a rename, a
# deletion and a restore under a taken name, and the file that took the
# name keeps its own.

def test_a_file_restored_beside_the_one_that_took_its_name_keeps_only_its_own_past(client, opened):
    project_id = opened["id"]
    client.post(f"/api/projects/{project_id}/file/new", json={"path": "notes.tex"})
    client.put(f"/api/projects/{project_id}/file",
               json={"path": "notes.tex", "text": "months of work", "compile": False})
    gone = client.delete(f"/api/projects/{project_id}/file", params={"path": "notes.tex"})
    assert gone.status_code == 200, gone.text
    entry = client.get(f"/api/projects/{project_id}/trash").json()["entries"][0]

    # Something else takes the name while it is in the trash.
    client.post(f"/api/projects/{project_id}/file/new", json={"path": "notes.tex"})
    client.put(f"/api/projects/{project_id}/file",
               json={"path": "notes.tex", "text": "a different file", "compile": False})

    back = client.post(f"/api/projects/{project_id}/trash/{entry['id']}/restore")
    assert back.status_code == 200, back.text
    renamed = back.json().get("renamed") or ""
    assert renamed and renamed != "notes.tex"

    came_back = client.get(f"/api/projects/{project_id}/history",
                           params={"path": renamed}).json()["versions"]
    assert [v["op"] for v in reversed(came_back)][-2:] == ["delete", "restore"]
    other = client.get(f"/api/projects/{project_id}/history",
                       params={"path": "notes.tex"}).json()["versions"]
    assert other and all(v["op"] != "delete" for v in other), (
        "the file that took the name inherited the deleted one's past"
    )


def test_a_trashed_files_history_is_still_reachable_by_its_old_name(client, opened):
    """`file_id_for` skips trashed records, so a question about a deleted
    file's past used to find nothing; the key is the trashed record's id."""
    project_id = opened["id"]
    client.post(f"/api/projects/{project_id}/file/new", json={"path": "draft.tex"})
    client.put(f"/api/projects/{project_id}/file",
               json={"path": "draft.tex", "text": "words", "compile": False})
    client.delete(f"/api/projects/{project_id}/file", params={"path": "draft.tex"})
    past = client.get(f"/api/projects/{project_id}/history",
                      params={"path": "draft.tex"}).json()["versions"]
    assert past and past[0]["op"] == "delete"


def test_a_rename_leaves_the_log_file_where_it_was(client, opened):
    """With the key the file's own, a rename is a map update and no log
    moves: the id is stable across it."""
    from server import main as server_main

    project_id = opened["id"]
    session = server_main.SESSIONS[project_id]
    client.put(f"/api/projects/{project_id}/file",
               json={"path": "main.tex", "text": "early words", "compile": False})
    key = session.collab.file_id_for("main.tex")
    log = session.history.log_dir / f"{key}.jsonl"
    assert log.exists()
    client.post(f"/api/projects/{project_id}/file/rename",
                json={"path": "main.tex", "to": "thesis.tex"})
    assert log.exists()
    assert session.collab.file_id_for("thesis.tex") == key
    assert session.history.path_of(key) == "thesis.tex"
    assert (session.history.root / "format").read_text(encoding="utf-8").strip() == "2"


# --- a restore of the file that is open --------------------------------------


def _document_text(client, project_id: str, path: str = "main.tex") -> str:
    from server import main as server_main

    session = server_main.SESSIONS[project_id]

    async def read():
        return str(session.collab.body(session.collab.file_id_for(path)))

    return client.portal.call(read)


def _settle(client, project_id: str) -> None:
    """The document written out, so the disk and the document agree."""
    from server import main as server_main

    session = server_main.SESSIONS[project_id]

    async def flush():
        session.collab.flush()

    client.portal.call(flush)


def test_restoring_a_text_file_puts_it_in_the_shared_document(client, opened, project_dir):
    """Found filming the README's history GIF: a paragraph deleted in the
    open editor, the version from before it restored, and the file on disk
    had the paragraph back while the editor went on showing it gone.

    The route reads the version as bytes, so a figure comes back whole, and
    handed those bytes to the shared document, which takes anything that is
    not a `str` for a binary and folds nothing in. So the document kept the
    deletion, and its next write to disk undid the restore."""
    project_id = opened["id"]
    save(client, project_id, "Kept.\n\nThe paragraph.\n", origin="tab-a")
    save(client, project_id, "Kept.\n", origin="tab-b")
    before = version_saying(client, project_id, "Kept.\n\nThe paragraph.\n")
    assert _document_text(client, project_id) == "Kept.\n"

    answer = client.post(f"/api/projects/{project_id}/history/restore",
                         json={"path": "main.tex", "sha": before["sha"]})
    assert answer.status_code == 200
    assert _document_text(client, project_id) == "Kept.\n\nThe paragraph.\n"

    # And the document writing itself out keeps it, rather than putting
    # the deletion back over the restored file.
    _settle(client, project_id)
    assert (project_dir / "main.tex").read_text(encoding="utf-8") == "Kept.\n\nThe paragraph.\n"


def test_a_label_can_name_the_whole_project_at_once(client, opened):
    save(client, opened["id"], "the text as it went to the advisor")
    answer = client.post(f"/api/projects/{opened['id']}/history/label-project",
                         json={"label": "  Sent   to advisor "})
    assert answer.status_code == 200, answer.text
    assert answer.json()["named"] >= 1
    labels = [v["label"] for v in versions(client, opened["id"])]
    assert labels[0] == "Sent to advisor"
    assert client.post(f"/api/projects/{opened['id']}/history/label-project",
                       json={"label": " "}).status_code == 400
