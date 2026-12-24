"""The CRDT store, and the loop it must not make.

The single most dangerous property in this design is that disk and document
each write to the other.  Most of what is here is about that loop staying
closed, because an unclosed one does not throw -- it duplicates a writer's
paragraphs and then converges every peer onto the result.
"""

import asyncio

import pytest

from nexttex.project import Project
from server.collab.store import CollabStore, edits_for, minimal_edit


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "paper"
    root.mkdir()
    (root / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\nHello.\n\\end{document}\n"
    )
    (root / "chapters").mkdir()
    (root / "chapters" / "one.tex").write_text("The first chapter.\n")
    return Project.open(root)


@pytest.fixture
def store(project):
    made = CollabStore(project)
    made.adopt()
    yield made
    made.close()


# --- the diff ---------------------------------------------------------------


@pytest.mark.parametrize("before, after", [
    ("", "hello"),
    ("hello", ""),
    ("hello", "hello"),
    ("hello", "hello world"),
    ("hello world", "hello"),
    ("abc", "xyz"),
    ("line one\nline two\n", "line one\nline CHANGED\n"),
    ("a" * 500, "a" * 250 + "b" + "a" * 250),
])
def test_a_diff_reconstructs_the_target(before, after):
    text = before
    for start, end, replacement in edits_for(before, after):
        text = text[:start] + replacement + text[end:]
    assert text == after


def test_no_change_is_no_edits():
    assert edits_for("same", "same") == []


def test_one_keystroke_is_one_small_splice():
    """The property a `git pull` depends on: an edit must not span the whole
    file, or a collaborator's untouched paragraphs are replaced with copies
    of themselves and their concurrent edits lose."""
    before = "chapter one\n" * 200
    after = before.replace("chapter one\n", "chapter ONE\n", 1)
    start, end, replacement = minimal_edit(before, after)
    assert end - start < 20
    assert len(replacement) < 20


# --- adopting a project -----------------------------------------------------


def test_adopt_lists_the_text_files(store):
    paths = {record["path"] for record in store.files.values()}
    assert "main.tex" in paths
    assert "chapters/one.tex" in paths


def test_a_files_id_is_its_history_slug(store):
    """So an existing project's version log stays attached with no migration."""
    from nexttex.history import slug_for

    assert store.file_id_for("main.tex") == slug_for("main.tex")


def test_adopting_twice_does_not_renumber(store):
    before = dict(store.files.items())
    store.adopt()
    after = {key: dict(value) for key, value in store.files.items()}
    assert set(before) == set(after)


def test_a_new_file_is_adopted_on_ingest(store, project):
    (project.root / "extra.tex").write_text("late arrival\n")
    assert store.ingest("extra.tex", "late arrival\n")
    assert store.file_id_for("extra.tex") is not None


def test_a_binary_file_is_not_given_a_text_document(store, project):
    (project.root / "figures").mkdir(exist_ok=True)
    (project.root / "figures" / "plot.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    store.adopt()
    file_id = store.file_id_for("figures/plot.png")
    assert file_id is not None
    assert store.files[file_id]["kind"] == "blob"
    assert store.body(file_id) is None


# --- disk into the document -------------------------------------------------


def test_the_document_opens_holding_what_the_file_says(store):
    text = store.body(store.file_id_for("chapters/one.tex"))
    assert str(text) == "The first chapter.\n"


def test_ingesting_an_outside_change_reaches_the_document(store, project):
    file_id = store.file_id_for("chapters/one.tex")
    store.body(file_id)
    (project.root / "chapters" / "one.tex").write_text("Rewritten elsewhere.\n")
    assert store.ingest("chapters/one.tex", "Rewritten elsewhere.\n")
    assert str(store.body(file_id)) == "Rewritten elsewhere.\n"


MULTIBYTE_HEAD = (
    "@article{Martínez2020,\n"
    "  author = {Martínez and González and Bäuml},\n"
    "  title = {Ångström scale – a study},\n"
    "}\n"
) * 6


def test_an_outside_edit_after_multibyte_text_lands_where_it_was_made(store, project):
    """The report's shape, exactly: a bibliography full of accented names,
    an entry appended from outside, then one of its lines rewritten from
    outside with ASCII replaced by two-byte characters.

    pycrdt indexes a Text in UTF-8 bytes and the diff is computed in
    Python's code points, so before the conversion every splice landed
    early by the number of extra bytes before it, and the writer's editor
    showed "@articløidstrup2014improved," while the file on disk was
    clean."""
    path = project.root / "chapters" / "one.tex"
    file_id = store.file_id_for("chapters/one.tex")
    body = store.body(file_id)
    before = MULTIBYTE_HEAD + "@article{SubotnikARPC,\n  abstract = {Detailed balance is discussed briefly.},\n}\n"
    path.write_text(before, encoding="utf-8")
    assert store.ingest("chapters/one.tex", before)
    assert str(body) == before

    entry = "@article{Smidstrup2014improved,\n  author = {S\\o{}ren Smidstrup and J{\\'{o}}nsson},\n  year = {2014},\n}\n"
    appended = before + entry
    path.write_text(appended, encoding="utf-8")
    assert store.ingest("chapters/one.tex", appended)
    assert str(body) == appended

    edited = appended.replace("S\\o{}ren Smidstrup and J{\\'{o}}nsson", "Søren Smidstrup and Jónsson")
    path.write_text(edited, encoding="utf-8")
    assert store.ingest("chapters/one.tex", edited)
    assert str(body) == edited


def test_a_four_byte_character_before_the_edit_does_not_move_it(store, project):
    """An astral character is one code point, two UTF-16 units and four
    bytes: the case that tells the three units apart."""
    file_id = store.file_id_for("chapters/one.tex")
    body = store.body(file_id)
    before = "The coupling 𝛼 is small.\nA second line.\n"
    assert store.ingest("chapters/one.tex", before)
    after = "The coupling 𝛼 is small.\nA second LINE, longer.\n"
    assert store.ingest("chapters/one.tex", after)
    assert str(body) == after


def test_a_document_that_disagrees_with_the_file_after_a_fold_is_replaced(store, project, monkeypatch, caplog):
    """The guard behind the conversion: whatever a diff does, the document
    an ingest leaves behind is the file it was told about, or the file is
    put in whole and the miss is logged."""
    import server.collab.store as module
    file_id = store.file_id_for("chapters/one.tex")
    body = store.body(file_id)
    assert store.ingest("chapters/one.tex", "one two three\n")
    # A diff that is off by one, standing in for any unit the store gets
    # wrong in the future.
    monkeypatch.setattr(module, "edits_for", lambda before, after: [(5, 8, "TWO")])
    with caplog.at_level("ERROR", logger="nexttex.collab"):
        assert store.ingest("chapters/one.tex", "one TWO three\n")
    assert str(body) == "one TWO three\n"
    assert any("chapters/one.tex" in record.getMessage() for record in caplog.records)


def test_ingesting_a_deletion_marks_the_file_rather_than_dropping_it(store, project):
    """A map delete concurrent with an edit is ambiguous; a flag is not."""
    file_id = store.file_id_for("chapters/one.tex")
    (project.root / "chapters" / "one.tex").unlink()
    assert store.ingest("chapters/one.tex", None, gone=True)
    # One file of two is half the project, so the first flush holds the
    # batch back to look at the folder again; the second calls it deleted.
    store.flush()
    assert store.files[file_id]["trashed"] is False
    store.flush()
    assert store.files[file_id]["trashed"] is True


def test_a_file_absent_for_an_instant_is_not_a_file_that_was_deleted(store, project):
    """The watcher saw the file missing; by the flush it is back.

    A tool that rewrites by unlinking and recreating, pdflatex writing its
    .aux by hand into a folder the app watches, leaves exactly that gap.
    The flag used to go on at the sighting, and the next flush, finding the
    file back on disk, moved it into this machine's trash without a word:
    an .aux vanished mid-run and its .log stayed, which took a long time
    to attribute.  The flag is shared state besides, so a peer whose flush
    landed inside the gap would have trashed its own copy before the
    retraction arrived.  So the flag goes on at the flush, and only if the
    file is still missing then.
    """
    file_id = store.file_id_for("chapters/one.tex")
    path = project.root / "chapters" / "one.tex"
    path.unlink()
    assert store.ingest("chapters/one.tex", None, gone=True)
    # Nothing has reached the manifest yet, so nothing has reached a peer.
    assert store.files[file_id]["trashed"] is False
    path.write_text("Rewritten by a tool that unlinks first.\n")
    store.flush()
    assert store.files[file_id]["trashed"] is False
    assert path.read_text() == "Rewritten by a tool that unlinks first.\n"
    assert store.file_id_for("chapters/one.tex") == file_id


def test_a_file_missing_when_the_project_opens_is_called_deleted_at_the_flush(project):
    """The same rule for the open-time sweep of an unshared project."""
    first = CollabStore(project)
    first.adopt()
    file_id = first.file_id_for("chapters/one.tex")
    first.close()
    (project.root / "chapters" / "one.tex").unlink()
    second = CollabStore(project)
    second.adopt()
    assert second.files[file_id]["trashed"] is False
    second.flush()
    # Held back once, as any batch naming half the project is.
    second.flush()
    assert second.files[file_id]["trashed"] is True
    second.close()


def test_a_file_that_cannot_be_read_is_not_a_file_that_is_gone(store, project):
    """`read_text` returns None for a file it cannot decode as well as for
    one that is not there, and the two were the same thing here.

    So every figure in the project was marked deleted the moment it was
    rewritten, and a `.tex` with one stray latin-1 byte went the same way. A
    trashed record stops being projected, so the file then quietly stopped
    being written for the rest of the session -- and on a shared project the
    trashing gossiped to everybody else.
    """
    file_id = store.file_id_for("chapters/one.tex")
    before = str(store.body(file_id))

    # What the watcher hands over for a file it could not decode.
    assert store.ingest("chapters/one.tex", None) is False
    assert store.files[file_id]["trashed"] is False
    assert str(store.body(file_id)) == before

    # And the file is still written afterwards.
    store.body(file_id).insert(0, "% still connected\n")
    store.flush()
    assert (project.root / "chapters" / "one.tex").read_text().startswith(
        "% still connected"
    )


# --- the loop ---------------------------------------------------------------


def test_ingesting_what_the_document_already_says_does_nothing(store):
    """The idempotence the whole design rests on."""
    file_id = store.file_id_for("chapters/one.tex")
    text = store.body(file_id)
    before = str(text)
    assert store.ingest("chapters/one.tex", before) is False
    assert str(text) == before


def test_a_projection_is_never_ingested_as_an_edit(store, project):
    """The write loop, in the smallest form that can happen.

    A change is made in the document, written out, and the watcher hands the
    file straight back.  If that were taken as an outside edit, the file
    would grow a copy of every change ever made to it.
    """
    file_id = store.file_id_for("chapters/one.tex")
    text = store.body(file_id)
    text += "A second sentence.\n"
    store.flush()

    on_disk = (project.root / "chapters" / "one.tex").read_text()
    assert on_disk == "The first chapter.\nA second sentence.\n"

    # The watcher, arriving late with exactly what we just wrote.
    assert store.ingest("chapters/one.tex", on_disk) is False
    assert str(text) == on_disk


def test_a_trailing_newline_difference_is_not_a_phantom_edit(store, project):
    """What a `git pull` of text the peer already has hands back."""
    file_id = store.file_id_for("chapters/one.tex")
    text = store.body(file_id)
    assert store.ingest("chapters/one.tex", str(text)) is False
    # And a genuine difference still lands.
    assert store.ingest("chapters/one.tex", str(text) + "\n") is True


def test_round_tripping_many_times_does_not_grow_the_file(store, project):
    """Twenty passes of write-then-ingest, which is what an editing session
    is.  Length is the assertion: a loop shows up as growth first."""
    file_id = store.file_id_for("chapters/one.tex")
    text = store.body(file_id)
    for n in range(20):
        text += f"line {n}\n"
        store.flush()
        store.ingest("chapters/one.tex",
                     (project.root / "chapters" / "one.tex").read_text())
    expected = "The first chapter.\n" + "".join(f"line {n}\n" for n in range(20))
    assert str(text) == expected
    assert (project.root / "chapters" / "one.tex").read_text() == expected


# --- the document out to disk -----------------------------------------------


def test_a_document_change_reaches_the_file(store, project):
    file_id = store.file_id_for("main.tex")
    text = store.body(file_id)
    text.insert(0, "% a comment\n")
    store.flush()
    assert (project.root / "main.tex").read_text().startswith("% a comment\n")


def test_writing_is_skipped_when_nothing_moved(store, project):
    file_id = store.file_id_for("main.tex")
    store.body(file_id)
    path = project.root / "main.tex"
    before = path.stat().st_mtime_ns
    store._dirty.add(file_id)
    store.flush()
    assert path.stat().st_mtime_ns == before


# --- persistence ------------------------------------------------------------


def test_a_document_survives_being_closed_and_opened(project):
    first = CollabStore(project)
    first.adopt()
    file_id = first.file_id_for("chapters/one.tex")
    first.body(file_id).insert(0, "Kept. ")
    first.flush()
    first.close()

    second = CollabStore(project)
    assert second.file_id_for("chapters/one.tex") == file_id
    assert str(second.body(file_id)).startswith("Kept. ")
    second.close()


def test_a_closed_store_opens_no_document(project):
    """`close` drops every subscription on the thread that made them, and
    a document opened afterwards would make one more that nothing drops
    until the garbage collector reaches it, on whichever thread that is.
    The re-scan a session arms 0.3 s after a file lands was the caller
    that reached a closed store; a document already open still answers,
    since its text is what a late reader was after."""
    store = CollabStore(project)
    store.adopt()
    open_id = store.file_id_for("main.tex")
    assert store.body(open_id) is not None
    # Adopted, so the manifest knows it, and never opened: `body` would
    # open it, and after `close` must not.
    later_id = store.file_id_for("chapters/one.tex")
    assert later_id not in store.texts
    store.close()
    assert store.body(open_id) is not None, "what was open stays readable"
    assert store.body(later_id) is None
    assert later_id not in store.texts
    assert store._subscriptions == []


def test_a_truncated_log_still_loads(project):
    """A machine that lost power mid-append. Every prefix of an update log is
    a valid document, so what survived must still open."""
    first = CollabStore(project)
    first.adopt()
    file_id = first.file_id_for("main.tex")
    first.body(file_id).insert(0, "% one\n")
    first.close()

    log = project.state_dir / "collab" / "docs" / f"{file_id}.y"
    blob = log.read_bytes()
    log.write_bytes(blob[: len(blob) - 3])

    second = CollabStore(project)
    assert second.body(file_id) is not None      # opened rather than raised
    second.close()


def test_rubbish_in_the_log_is_not_fatal(project):
    store = CollabStore(project)
    store.adopt()
    file_id = store.file_id_for("main.tex")
    store.body(file_id)
    store.close()

    log = project.state_dir / "collab" / "docs" / f"{file_id}.y"
    log.write_bytes(b"not a nexttex document at all")

    again = CollabStore(project)
    assert str(again.body(file_id)) == (project.root / "main.tex").read_text()
    again.close()


# --- the diff has to be cheap ----------------------------------------------


def big_chapter(lines: int = 900) -> str:
    return "\n".join(
        f"Line {n} of a chapter with a reasonable amount of prose in it."
        for n in range(lines)
    )


def test_diffing_a_large_chapter_is_fast():
    """The bench caught this at thirty-four seconds.

    `difflib.SequenceMatcher` is quadratic in the worst case, and it was
    being handed both whole files. Appending one line to a fifty-kilobyte
    chapter is the most ordinary thing an agent or a `git pull` can do, and
    it froze the server for over half a minute. The fix is to trim the
    common prefix and suffix first, which is linear and leaves almost
    nothing behind for the common shapes.

    The threshold is deliberately loose: this is a guard against the
    quadratic behaviour coming back, not a benchmark.
    """
    import time

    before = big_chapter()
    for after in (
        before + "\n% one more line\n",
        before.replace("Line 450", "Line 450!", 1),
        "something else entirely\n" * 900,
    ):
        start = time.perf_counter()
        spans = edits_for(before, after)
        elapsed = time.perf_counter() - start
        assert elapsed < 0.5, f"took {elapsed:.2f}s"
        # And still correct.
        text = before
        for at, end, replacement in spans:
            text = text[:at] + replacement + text[end:]
        assert text == after


def test_separate_changes_stay_separate_in_a_large_file():
    """The reason this is not just one splice.

    Three paragraphs change in a long chapter. One splice covering all three
    would span everything between them, so a collaborator editing a fourth
    paragraph inside that span would lose it.
    """
    before = big_chapter()
    after = (before
             .replace("Line 100 ", "CHANGED 100 ")
             .replace("Line 400 ", "CHANGED 400 ")
             .replace("Line 800 ", "CHANGED 800 "))
    spans = edits_for(before, after)
    assert len(spans) == 3
    # And none of them reaches across the untouched text between.
    assert all(end - start < 200 for start, end, _ in spans)


def test_a_wholesale_replacement_is_one_splice():
    """Two files that differ everywhere have no useful correspondence, and
    looking for one is where the time went."""
    before = big_chapter()
    assert len(edits_for(before, "nothing like the original\n" * 900)) == 1


# --- one bad write must not lose the others --------------------------------


def test_a_file_that_cannot_be_written_does_not_take_the_others_with_it(
    store, project,
):
    """`flush` emptied the pending set before writing anything, and caught
    only OSError. A record whose path names a directory made
    `write_atomically` raise `NotAFile`, which lost every other pending write
    in the same batch -- and the exception disappeared into the event loop,
    because the flush runs from a timer.
    """
    from pycrdt import Map

    (project.root / "a-folder").mkdir()
    store.files["deadbeefdeadbeef"] = Map({
        "path": "a-folder", "kind": "text", "size": 0, "trashed": False,
    })
    store.body("deadbeefdeadbeef")

    good = store.file_id_for("chapters/one.tex")
    store.body(good).insert(0, "% must survive\n")
    store._dirty.add("deadbeefdeadbeef")
    store._dirty.add(good)

    store.flush()      # must not raise

    assert (project.root / "chapters" / "one.tex").read_text().startswith(
        "% must survive"
    )


def test_a_failed_write_is_tried_again(store, project):
    """It stays dirty rather than being dropped on the floor."""
    from pycrdt import Map

    (project.root / "another-folder").mkdir()
    store.files["cafecafecafecafe"] = Map({
        "path": "another-folder", "kind": "text", "size": 0, "trashed": False,
    })
    store.body("cafecafecafecafe").insert(0, "text with nowhere to go")
    store._dirty.add("cafecafecafecafe")

    store.flush()
    assert "cafecafecafecafe" in store._dirty


def test_a_script_recorded_as_a_blob_is_promoted_to_text_on_the_next_open(
    store, project,
):
    """A project opened by a ResearchTex that called `.py` binary carries its
    scripts as blobs, and a blob has no document for the editor to bind to.
    The record is promoted in place, under the same id, and its body is the
    file on disk."""
    (project.root / "scripts").mkdir(exist_ok=True)
    (project.root / "scripts" / "fig.py").write_text("print('hi')\n")
    store.adopt()
    file_id = store.file_id_for("scripts/fig.py")
    assert store.files[file_id]["kind"] == "text"
    # The state an older install left behind.
    store.files[file_id]["kind"] = "blob"
    store.adopt()
    assert store.file_id_for("scripts/fig.py") == file_id
    assert store.files[file_id]["kind"] == "text"
    assert str(store.body(file_id)) == "print('hi')\n"


def test_a_text_record_is_never_demoted_by_adopt(store, project):
    """The other direction would take a document somebody may be editing
    away, so a record the tree now calls binary keeps its document."""
    file_id = store.file_id_for("main.tex")
    (project.root / "main.tex").rename(project.root / "main.bin")
    store.files[file_id]["path"] = "main.bin"
    store.adopt()
    assert store.files[file_id]["kind"] == "text"


# --- the key a version is filed under -----------------------------------------


@pytest.mark.asyncio
async def test_key_for_from_a_worker_thread_adopts_on_the_loop(project):
    """The history records versions off the loop, and asks the store for
    the key there.  A path the manifest has not seen yet is adopted on the
    way, which writes the manifest map, and pycrdt objects belong to the
    thread that built them: the resolver hops back to the loop rather
    than touching the map from the worker."""
    import threading

    store = CollabStore(project)
    store.adopt()
    try:
        (project.root / "chapters" / "two.tex").write_text("A late chapter.\n")
        assert store.file_id_for("chapters/two.tex") is None
        loop_thread = threading.get_ident()
        ran_on: list[int] = []
        here = store._key_for_here

        def watched(relative):
            ran_on.append(threading.get_ident())
            return here(relative)

        store._key_for_here = watched
        file_id = await asyncio.to_thread(store.key_for, "chapters/two.tex")
        assert file_id and store.file_id_for("chapters/two.tex") == file_id
        assert ran_on == [loop_thread]
        # And on the loop itself it answers in place, with no hop.
        assert store.key_for("chapters/two.tex") == file_id
        assert ran_on == [loop_thread, loop_thread]
    finally:
        store.close()


def test_a_long_log_is_not_encoded_on_every_flush(tmp_path, monkeypatch):
    """Deciding whether a document's log has outgrown a snapshot encoded
    the whole document on every flush once the log passed 64 kB: 4 to
    5 ms each for a 2 MB file. The size measured last is remembered, and
    the document is encoded again only once the log has outgrown that.
    A log that does outgrow it is still compacted."""
    from pycrdt import Doc, Text
    from server.collab import persist

    path = tmp_path / "doc.y"
    doc = Doc()
    text = doc.get("text", type=Text)
    text += "x" * 20_000
    persist.snapshot(path, doc)
    for _ in range(4):
        persist.append(path, b"\0" * (persist.COMPACT_FLOOR // 2))

    encoded = []
    real = Doc.get_update
    monkeypatch.setattr(Doc, "get_update", lambda self, *a: encoded.append(1) or real(self, *a))
    known: dict = {}
    assert persist.should_compact(path, doc, known) is False
    for _ in range(5):
        assert persist.should_compact(path, doc, known) is False
    assert len(encoded) == 1

    for _ in range(4):
        persist.append(path, b"\0" * persist.COMPACT_FLOOR)
    assert persist.should_compact(path, doc, known) is True
    assert len(encoded) == 2
