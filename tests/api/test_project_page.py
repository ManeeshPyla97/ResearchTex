"""`GET /api/projects/{id}/first-page`: a project's first page for its tile."""

import shutil

import pytest

from nexttex import first_page
from tests.test_first_page import tiny_pdf


def test_a_project_never_built_says_so(client, project):
    answer = client.get(f"/api/projects/{project['id']}/first-page")
    assert answer.status_code == 404
    assert answer.json()["detail"] == first_page.NOTHING_BUILT


def test_an_unknown_project_is_404(client):
    assert client.get("/api/projects/nothing/first-page").status_code == 404


@pytest.mark.skipif(shutil.which("pdftocairo") is None, reason="pdftocairo is not installed")
def test_a_built_project_has_its_page_and_an_etag(client, project, project_dir):
    (project_dir / "build").mkdir(exist_ok=True)
    (project_dir / "build" / "main.pdf").write_bytes(tiny_pdf())
    answer = client.get(f"/api/projects/{project['id']}/first-page")
    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"] == "image/png"
    etag = answer.headers["etag"]
    again = client.get(f"/api/projects/{project['id']}/first-page", headers={"If-None-Match": etag})
    assert again.status_code == 304
    # Forgetting the project takes its picture with it.
    client.delete(f"/api/projects/{project['id']}")
    assert not list(first_page.pages_dir().glob(f"{project['id']}-*.png"))
