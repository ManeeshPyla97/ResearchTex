"""The folder routes: make, rename and remove a folder, and move a project.

No route takes a path: a folder's id is made by the server and checked
against its pattern, so a crafted one is a 404 and never reaches a file."""

import shutil


def listing(client):
    return client.get("/api/projects").json()


def row(client, project_id):
    return next(p for p in listing(client)["projects"] if p["id"] == project_id)


def test_the_list_carries_the_folders(client, project):
    answer = listing(client)
    assert answer["folders"] == []
    assert row(client, project["id"])["folder"] == ""


def test_a_folder_is_made_with_a_project_in_it(client, project):
    made = client.post("/api/folders", json={"name": "New folder", "project": project["id"]})
    assert made.status_code == 200, made.text
    folder = made.json()
    assert folder["name"] == "New folder"
    assert listing(client)["folders"] == [folder]
    assert row(client, project["id"])["folder"] == folder["id"]


def test_a_folder_is_renamed_and_removed_and_its_project_stays(client, project):
    folder = client.post("/api/folders", json={"name": "Grants", "project": project["id"]}).json()
    renamed = client.post(f"/api/folders/{folder['id']}/name", json={"name": "Grants 2027"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Grants 2027"
    assert client.delete(f"/api/folders/{folder['id']}").status_code == 200
    assert listing(client)["folders"] == []
    assert row(client, project["id"])["folder"] == ""
    assert client.delete(f"/api/folders/{folder['id']}").status_code == 404


def test_a_project_moves_in_and_out(client, project):
    folder = client.post("/api/folders", json={"name": "Papers"}).json()
    moved = client.post(f"/api/projects/{project['id']}/folder", json={"folder": folder["id"]})
    assert moved.status_code == 200, moved.text
    assert row(client, project["id"])["folder"] == folder["id"]
    client.post(f"/api/projects/{project['id']}/folder", json={"folder": ""})
    assert row(client, project["id"])["folder"] == ""


def test_restore_puts_a_project_back_in_its_folder(client, project):
    folder = client.post("/api/folders", json={"name": "Papers", "project": project["id"]}).json()
    client.post(f"/api/projects/{project['id']}/state", json={"state": "trashed"})
    assert row(client, project["id"])["folder"] == folder["id"]
    client.post(f"/api/projects/{project['id']}/state", json={"state": "active"})
    assert row(client, project["id"])["folder"] == folder["id"]


def test_a_duplicate_starts_in_the_same_folder(client, project, project_dir):
    folder = client.post("/api/folders", json={"name": "Letters", "project": project["id"]}).json()
    copy = client.post(f"/api/projects/{project['id']}/duplicate")
    assert copy.status_code == 200, copy.text
    try:
        assert row(client, copy.json()["id"])["folder"] == folder["id"]
    finally:
        shutil.rmtree(project_dir.parent / f"{project_dir.name} copy", ignore_errors=True)


def test_bad_names_are_refused_in_the_screens_words(client, project):
    client.post("/api/folders", json={"name": "Grants"})
    taken = client.post("/api/folders", json={"name": "grants"})
    assert taken.status_code == 400
    assert taken.json()["detail"] == "A folder called grants is already there."
    assert client.post("/api/folders", json={"name": "  "}).status_code == 400
    assert client.post("/api/folders", json={"name": "x" * 81}).status_code == 400
    assert len(listing(client)["folders"]) == 1


def test_unknown_and_crafted_ids_are_404(client, project):
    assert client.post("/api/folders", json={"name": "A", "project": "nothing"}).status_code == 404
    assert listing(client)["folders"] == []
    # An encoded slash never routes at all.
    assert client.post("/api/folders/..%2F..%2Fetc/name", json={"name": "B"}).status_code >= 400
    for bad in ("f0123456789", "fzzzzzzzzzz", "F0123456789", "f01234567890"):
        assert client.post(f"/api/folders/{bad}/name", json={"name": "B"}).status_code == 404
        assert client.delete(f"/api/folders/{bad}").status_code == 404
        assert client.post(f"/api/projects/{project['id']}/folder", json={"folder": bad}).status_code == 404
    assert client.post("/api/projects/nothing/folder", json={"folder": ""}).status_code == 404
