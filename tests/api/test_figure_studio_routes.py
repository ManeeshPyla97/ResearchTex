"""The Figure studio's two routes: the fence, the answers and the refusals."""

import pytest

ESCAPES = [
    "../outside.csv",
    "scripts/../../outside.csv",
    "/etc/passwd",
    "./../../outside.csv",
]

CSV = "t,signal\n0,1.0\n1,2.0\n2,3.0\n"
CHOICES = {"x": "t", "y": ["signal"], "preset": "acs", "name": "demo"}


def put_data(project_dir):
    (project_dir / "data.csv").write_text(CSV, encoding="utf-8")


def test_columns_of_a_data_file_come_back(client, opened, project_dir):
    put_data(project_dir)
    answer = client.get(
        f"/api/projects/{opened['id']}/figures/studio/columns", params={"path": "data.csv"},
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["columns"] == ["t", "signal"]


@pytest.mark.parametrize("path", ESCAPES)
def test_columns_cannot_read_outside_the_project(client, opened, path):
    answer = client.get(
        f"/api/projects/{opened['id']}/figures/studio/columns", params={"path": path},
    )
    assert answer.status_code in (400, 403, 404)


@pytest.mark.parametrize("path", ESCAPES)
def test_the_script_route_cannot_name_a_data_file_outside_the_project(
    client, opened, path,
):
    answer = client.post(
        f"/api/projects/{opened['id']}/figures/studio/script",
        json={"data": path, "choices": CHOICES},
    )
    assert answer.status_code in (400, 403, 404)


def test_the_script_comes_back_with_where_to_save_it(client, opened, project_dir):
    put_data(project_dir)
    answer = client.post(
        f"/api/projects/{opened['id']}/figures/studio/script",
        json={"data": "data.csv", "choices": CHOICES},
    )
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["path"] == "scripts/studio_demo.py"
    assert "figure(3.25, aspect=0.62)" in body["text"]
    assert (project_dir / "scripts" / "figure.py").is_file()


def test_a_bad_choice_is_a_400_that_says_what(client, opened, project_dir):
    put_data(project_dir)
    answer = client.post(
        f"/api/projects/{opened['id']}/figures/studio/script",
        json={"data": "data.csv", "choices": {**CHOICES, "preset": "nope"}},
    )
    assert answer.status_code == 400
    assert "journal" in answer.json()["detail"]


def test_a_notes_file_is_not_data(client, opened, project_dir):
    (project_dir / "notes.md").write_text("# hi\n", encoding="utf-8")
    answer = client.get(
        f"/api/projects/{opened['id']}/figures/studio/columns", params={"path": "notes.md"},
    )
    assert answer.status_code == 400


def test_the_script_carries_the_font_and_the_colours(client, opened, project_dir):
    put_data(project_dir)
    answer = client.post(
        f"/api/projects/{opened['id']}/figures/studio/script",
        json={"data": "data.csv", "choices": {**CHOICES, "palette": "ocean", "font": "pyla"}},
    )
    assert answer.status_code == 200, answer.text
    text = answer.json()["text"]
    assert "'#03396C'" in text and "'Times New Roman'" in text


def test_the_columns_come_with_a_sample_for_the_sketch(client, opened, project_dir):
    put_data(project_dir)
    answer = client.get(
        f"/api/projects/{opened['id']}/figures/studio/columns", params={"path": "data.csv"},
    )
    assert answer.json()["sample"] == [["0", "1.0"], ["1", "2.0"], ["2", "3.0"]]


def test_the_options_for_the_screen_come_back(client, opened):
    answer = client.get(f"/api/projects/{opened['id']}/figures/studio/options")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["palettes"][0]["name"] == "ocean"
    assert "pyla" in body["fonts"]
