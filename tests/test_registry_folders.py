"""Folders on the projects screen are kept beside the registry.

A folder is ResearchTex's own grouping: `folders.json` holds the folders, and a
registry entry names the one it is in. Nothing on disk moves, and losing
the grouping loses nothing else."""

import json

import pytest

# `FolderRefused` is a `ValueError`. The tests ask for that rather than the
# class itself: another test reloads `nexttex.project`, and a class imported
# here before the reload is not the one raised after it.

from nexttex.project import Registry


def project(tmp_path, name):
    folder = tmp_path / name
    folder.mkdir()
    (folder / "main.tex").write_text("\\documentclass{article}\n")
    return folder


def listed(registry, root):
    return next(p for p in registry.list() if p["path"] == str(root.resolve()))


def test_a_folder_is_made_renamed_and_removed(tmp_path):
    registry = Registry(tmp_path / "projects.json")
    grants = registry.add_folder("  Grants\n 2027 ")
    assert grants["name"] == "Grants 2027"
    assert registry.folders() == [grants]
    renamed = registry.rename_folder(grants["id"], "Grants")
    assert renamed["name"] == "Grants"
    assert registry.remove_folder(grants["id"])
    assert registry.folders() == []
    assert not registry.remove_folder(grants["id"])
    assert registry.rename_folder(grants["id"], "Again") is None


def test_a_project_moves_in_and_out(tmp_path):
    registry = Registry(tmp_path / "projects.json")
    paper = project(tmp_path, "paper")
    registry.add(paper)
    papers = registry.add_folder("Papers")
    assert listed(registry, paper)["folder"] == ""
    assert registry.set_folder(paper, papers["id"])
    assert listed(registry, paper)["folder"] == papers["id"]
    assert registry.set_folder(paper, "")
    assert listed(registry, paper)["folder"] == ""


def test_removing_a_folder_keeps_its_projects(tmp_path):
    registry = Registry(tmp_path / "projects.json")
    paper, letter = project(tmp_path, "paper"), project(tmp_path, "letter")
    registry.add(paper)
    registry.add(letter)
    papers = registry.add_folder("Papers")
    registry.set_folder(paper, papers["id"])
    registry.set_folder(letter, papers["id"])
    registry.remove_folder(papers["id"])
    assert [p["folder"] for p in registry.list()] == ["", ""]
    assert len(registry.list()) == 2
    assert paper.is_dir() and letter.is_dir()


def test_archive_trash_and_restore_keep_the_folder(tmp_path):
    registry = Registry(tmp_path / "projects.json")
    paper = project(tmp_path, "paper")
    registry.add(paper)
    papers = registry.add_folder("Papers")
    registry.set_folder(paper, papers["id"])
    for state in ("archived", "trashed", "active"):
        registry.set_state(paper, state)
        assert listed(registry, paper)["folder"] == papers["id"]
    # Adding the folder again, as the open routes do, keeps it as well.
    registry.add(paper)
    assert listed(registry, paper)["folder"] == papers["id"]


def test_a_relocated_project_keeps_its_folder(tmp_path):
    registry = Registry(tmp_path / "projects.json")
    paper = project(tmp_path, "paper")
    registry.add(paper)
    papers = registry.add_folder("Papers")
    registry.set_folder(paper, papers["id"])
    moved = tmp_path / "moved"
    paper.rename(moved)
    registry.relocate(paper, moved)
    assert listed(registry, moved)["folder"] == papers["id"]


@pytest.mark.parametrize("name", ["", "  \n ", "x" * 81])
def test_an_empty_or_overlong_name_is_refused(tmp_path, name):
    registry = Registry(tmp_path / "projects.json")
    with pytest.raises(ValueError):
        registry.add_folder(name)
    assert registry.folders() == []


def test_two_folders_never_share_a_name(tmp_path):
    registry = Registry(tmp_path / "projects.json")
    grants = registry.add_folder("Grants")
    papers = registry.add_folder("Papers")
    with pytest.raises(ValueError, match="A folder called grants is already there."):
        registry.add_folder("grants")
    with pytest.raises(ValueError):
        registry.rename_folder(papers["id"], "GRANTS")
    # A folder may take its own name in another case.
    assert registry.rename_folder(grants["id"], "GRANTS")["name"] == "GRANTS"


def test_a_project_cannot_go_into_a_folder_that_is_not_there(tmp_path):
    registry = Registry(tmp_path / "projects.json")
    paper = project(tmp_path, "paper")
    registry.add(paper)
    with pytest.raises(ValueError):
        registry.set_folder(paper, "f0123456789")


def test_a_folder_that_is_gone_reads_as_none(tmp_path):
    registry = Registry(tmp_path / "projects.json")
    paper = project(tmp_path, "paper")
    registry.add(paper)
    papers = registry.add_folder("Papers")
    registry.set_folder(paper, papers["id"])
    # The folders file lost, or written by hand without it.
    registry.folders_path.write_text("[]")
    assert listed(registry, paper)["folder"] == ""
    registry.folders_path.write_text("not json")
    assert registry.folders() == []
    assert listed(registry, paper)["folder"] == ""


def test_a_registry_from_before_folders_reads_every_project_loose(tmp_path):
    paper = project(tmp_path, "paper")
    path = tmp_path / "projects.json"
    path.write_text(json.dumps([
        {"path": str(paper.resolve()), "name": "paper", "last_opened": 1.0,
         "state": "active", "state_at": 0.0},
    ]))
    registry = Registry(path)
    [row] = registry.list()
    assert row["folder"] == ""
    assert registry.folders() == []


def test_a_malformed_folder_is_skipped(tmp_path):
    registry = Registry(tmp_path / "projects.json")
    registry.folders_path.write_text(json.dumps([
        {"id": "f0123456789", "name": "Kept", "created": 1.0},
        {"id": "../escape", "name": "Bad id"},
        {"id": "f0123456789", "name": "Duplicate id"},
        {"id": "fabcdefabcd", "name": "   "},
        "not an object",
    ]))
    assert [f["name"] for f in registry.folders()] == ["Kept"]
