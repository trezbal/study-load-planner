"""Feladatkezelés ellenőrzése helyettesített HTTP-válaszokkal."""

from datetime import date

import httpx
import pytest
from streamlit.testing.v1 import AppTest


def task_page():
    from frontend.api_client import ApiClient
    from frontend.views.tasks import render

    render(ApiClient("http://test-backend", timeout=3))


def test_frontend_displays_tasks_and_refreshes(monkeypatch):
    tasks = [
        {
            "id": 4,
            "subject_id": 2,
            "subject_name": "Programozás",
            "title": "Első ZH",
            "task_type": "zh",
            "deadline": "2026-12-05",
            "remaining_hours": "2.50",
            "importance": 5,
            "is_completed": False,
        },
        {
            "id": 8,
            "subject_id": 2,
            "subject_name": "Programozás",
            "title": "Beadandó",
            "task_type": "beadando",
            "deadline": "2026-12-17",
            "remaining_hours": "0.00",
            "importance": 1,
            "is_completed": True,
        },
    ]
    responses = [tasks, []]
    requests = []

    def fake_get(url, *, timeout):
        if url.endswith("/subjects"):
            return httpx.Response(
                200, json=[{"id": 2, "name": "Programozás"}],
                request=httpx.Request("GET", url),
            )
        requests.append((url, timeout))
        return httpx.Response(
            200, json=responses.pop(0), request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    app = AppTest.from_function(task_page).run()

    assert not app.exception
    assert not app.error
    assert app.title[0].value == "Feladatok"
    assert [tab.label for tab in app.tabs] == ["Lista", "Új feladat", "Módosítás"]
    rows = app.dataframe[0].value.to_dict("records")
    assert rows == [
        {**tasks[0], "task_type": "ZH", "deadline": date(2026, 12, 5), "remaining_hours": 2.5},
        {**tasks[1], "task_type": "Beadandó", "deadline": date(2026, 12, 17), "remaining_hours": 0.0},
    ]
    assert app.caption[0].value == "Összesen: 2 feladat"

    app.button(key="tasks_refresh").click().run()

    assert not app.exception
    assert not app.error
    assert not app.dataframe
    assert app.info[0].value == "Még nincs felvett feladat."
    assert not app.tabs[2].selectbox
    assert "Még nincs módosítható feladat" in app.tabs[2].info[0].value
    assert requests == [("http://test-backend/tasks", 3)] * 2


def test_frontend_explains_empty_task_list(monkeypatch):
    def fake_get(url, *, timeout):
        return httpx.Response(200, json=[], request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_get)
    app = AppTest.from_function(task_page).run()

    assert not app.exception
    assert not app.error
    assert not app.dataframe
    assert app.info[0].value == "Még nincs felvett feladat."


@pytest.mark.parametrize("failure", ["timeout", "http-error", "invalid-json"])
def test_frontend_handles_unavailable_or_invalid_task_list(monkeypatch, failure):
    def fake_get(url, *, timeout):
        request = httpx.Request("GET", url)
        if url.endswith("/subjects"):
            return httpx.Response(200, json=[], request=request)
        if failure == "timeout":
            raise httpx.ConnectTimeout("private-connection-details", request=request)
        if failure == "http-error":
            return httpx.Response(503, text="private-connection-details", request=request)
        return httpx.Response(200, text="not-json", request=request)

    monkeypatch.setattr(httpx, "get", fake_get)
    app = AppTest.from_function(task_page).run()

    assert not app.exception
    assert len(app.error) == 1
    assert not app.dataframe
    assert "private-connection-details" not in app.error[0].value


def test_frontend_creates_task_and_updates_list(monkeypatch):
    subjects = [{"id": 2, "name": "Adatbázisok"}, {"id": 7, "name": "Programozás"}]
    tasks = []
    requests = []

    def fake_get(url, *, timeout):
        data = subjects if url.endswith("/subjects") else tasks
        return httpx.Response(200, json=data, request=httpx.Request("GET", url))

    def fake_post(url, *, json, timeout):
        requests.append((url, json, timeout))
        task = {"id": 11, "subject_name": "Programozás", "is_completed": False, **json}
        tasks.append(task)
        return httpx.Response(201, json=task, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "post", fake_post)
    app = AppTest.from_function(task_page).run()
    assert requests == []

    app.selectbox(key="task_create_subject").select(7)
    app.text_input(key="task_create_title").set_value("  Beadandó  ")
    app.selectbox(key="task_create_type").select("beadando")
    app.date_input(key="task_create_deadline").set_value(date(2026, 12, 17))
    app.number_input(key="task_create_hours").set_value(0.0)
    app.number_input(key="task_create_importance").set_value(5)
    app.button(key="task_create_submit").click().run()

    assert not app.exception
    assert not app.error
    assert app.success[0].value == "A feladat mentése sikerült."
    assert app.text_input(key="task_create_title").value == ""
    assert app.selectbox(key="task_create_subject").value == 2
    assert app.selectbox(key="task_create_type").value == "zh"
    assert app.date_input(key="task_create_deadline").value == date.today()
    assert app.number_input(key="task_create_hours").value == 1.0
    assert app.number_input(key="task_create_importance").value == 1
    assert requests == [
        (
            "http://test-backend/tasks",
            {
                "subject_id": 7, "title": "Beadandó", "task_type": "beadando",
                "deadline": "2026-12-17", "remaining_hours": "0.00", "importance": 5,
            },
            3,
        )
    ]
    row = app.dataframe[0].value.to_dict("records")[0]
    assert row["subject_name"] == "Programozás"
    assert row["title"] == "Beadandó"
    assert row["task_type"] == "Beadandó"
    assert row["remaining_hours"] == 0.0
    assert row["is_completed"] is False

    app.button(key="tasks_refresh").click().run()
    assert not app.exception
    assert len(requests) == 1


@pytest.mark.parametrize("failure", ["empty-title", "http-error", "timeout", "maintenance"])
def test_frontend_handles_failed_task_creation(monkeypatch, failure):
    requests = []

    def fake_get(url, *, timeout):
        data = [{"id": 7, "name": "Programozás"}] if url.endswith("/subjects") else []
        return httpx.Response(200, json=data, request=httpx.Request("GET", url))

    def fake_post(url, *, json, timeout):
        requests.append(json)
        request = httpx.Request("POST", url)
        if failure == "maintenance":
            return httpx.Response(503, headers={"X-Maintenance-Mode": "true"}, request=request)
        if failure == "timeout":
            raise httpx.ReadTimeout("private-connection-details", request=request)
        return httpx.Response(503, text="private-connection-details", request=request)

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "post", fake_post)
    app = AppTest.from_function(task_page).run()
    title = "   " if failure == "empty-title" else "ZH"
    app.text_input(key="task_create_title").set_value(title)
    app.selectbox(key="task_create_type").select("beadando")
    app.number_input(key="task_create_hours").set_value(2.5)
    app.number_input(key="task_create_importance").set_value(5)
    app.button(key="task_create_submit").click().run()

    assert not app.exception
    assert not app.success
    assert len(app.error) == 1
    assert "private-connection-details" not in app.error[0].value
    assert app.text_input(key="task_create_title").value == title
    assert app.selectbox(key="task_create_type").value == "beadando"
    assert app.number_input(key="task_create_hours").value == 2.5
    assert app.number_input(key="task_create_importance").value == 5
    if failure == "maintenance":
        assert app.error[0].value == "Az alkalmazás karbantartás alatt áll. Próbáld újra később."
    if failure == "empty-title":
        assert requests == []
        assert app.error[0].value == "Add meg a feladat címét."
    else:
        assert len(requests) == 1


@pytest.mark.parametrize("unavailable", [False, True])
def test_frontend_requires_subjects_before_task_creation(monkeypatch, unavailable):
    def fake_get(url, *, timeout):
        status = 503 if unavailable and url.endswith("/subjects") else 200
        return httpx.Response(status, json=[], request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_get)
    app = AppTest.from_function(task_page).run()

    assert not app.exception
    assert not app.tabs[1].text_input
    assert not app.tabs[1].button
    if unavailable:
        assert app.tabs[1].error
    else:
        assert "vegyél fel egy tantárgyat" in app.tabs[1].info[0].value


@pytest.mark.parametrize(("hours", "completed"), [(3.0, True), (0.0, False)])
def test_frontend_updates_selected_task_and_refreshes_list(monkeypatch, hours, completed):
    tasks = [
        {
            "id": 4, "subject_id": 2, "subject_name": "Programozás",
            "title": "ZH", "task_type": "zh", "deadline": "2026-12-05",
            "remaining_hours": "2.50", "importance": 2, "is_completed": True,
        },
        {
            "id": 8, "subject_id": 2, "subject_name": "Programozás",
            "title": "Beadandó", "task_type": "beadando", "deadline": "2026-12-17",
            "remaining_hours": "4.00", "importance": 3, "is_completed": False,
        },
    ]
    requests = []

    def fake_get(url, *, timeout):
        data = [] if url.endswith("/subjects") else tasks
        return httpx.Response(200, json=data, request=httpx.Request("GET", url))

    def fake_patch(url, *, json, timeout):
        requests.append((url, json, timeout))
        tasks[1].update(json)
        return httpx.Response(200, json=tasks[1], request=httpx.Request("PATCH", url))

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "patch", fake_patch)
    app = AppTest.from_function(task_page).run()
    assert app.number_input(key="task_update_hours_4").value == 2.5
    assert app.checkbox(key="task_update_completed_4").value is True

    app.selectbox(key="task_update_select").select(8).run()
    assert not app.exception
    assert app.number_input(key="task_update_hours_8").value == 4.0
    assert app.checkbox(key="task_update_completed_8").value is False
    assert requests == []

    app.number_input(key="task_update_hours_8").set_value(hours)
    app.checkbox(key="task_update_completed_8").set_value(completed)
    app.button(key="task_update_submit").click().run()

    expected_hours = 0.0 if completed else hours
    assert not app.exception
    assert not app.error
    assert app.tabs[2].success[0].value == "A feladat módosítása sikerült."
    assert app.selectbox(key="task_update_select").value == 8
    assert app.number_input(key="task_update_hours_8").value == expected_hours
    assert app.checkbox(key="task_update_completed_8").value is completed
    rows = app.dataframe[0].value.to_dict("records")
    assert rows[0]["remaining_hours"] == 2.5
    assert rows[0]["is_completed"] is True
    assert rows[1]["remaining_hours"] == expected_hours
    assert rows[1]["is_completed"] is completed

    app.button(key="tasks_refresh").click().run()
    assert not app.exception
    assert not app.success
    assert requests == [
        (
            "http://test-backend/tasks/8",
            {"remaining_hours": f"{expected_hours:.2f}", "is_completed": completed},
            3,
        )
    ]


@pytest.mark.parametrize("failure", [404, 503, "timeout", "maintenance"])
def test_frontend_preserves_changes_when_task_update_fails(monkeypatch, failure):
    task = {
        "id": 4, "subject_id": 2, "subject_name": "Programozás",
        "title": "ZH", "task_type": "zh", "deadline": "2026-12-05",
        "remaining_hours": "2.50", "importance": 2, "is_completed": False,
    }
    requests = []

    def fake_get(url, *, timeout):
        data = [] if url.endswith("/subjects") else [task]
        return httpx.Response(200, json=data, request=httpx.Request("GET", url))

    def fake_patch(url, *, json, timeout):
        requests.append(json)
        request = httpx.Request("PATCH", url)
        if failure == "maintenance":
            return httpx.Response(503, headers={"X-Maintenance-Mode": "true"}, request=request)
        if failure == "timeout":
            raise httpx.ReadTimeout("private-connection-details", request=request)
        return httpx.Response(failure, text="private-connection-details", request=request)

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "patch", fake_patch)
    app = AppTest.from_function(task_page).run()
    app.number_input(key="task_update_hours_4").set_value(1.25)
    app.checkbox(key="task_update_completed_4").set_value(True)
    app.button(key="task_update_submit").click().run()

    assert not app.exception
    assert not app.success
    assert len(app.tabs[2].error) == 1
    if failure == "maintenance":
        assert app.error[0].value == "Az alkalmazás karbantartás alatt áll. Próbáld újra később."
    assert "private-connection-details" not in app.error[0].value
    assert app.number_input(key="task_update_hours_4").value == 1.25
    assert app.checkbox(key="task_update_completed_4").value is True
    assert app.dataframe[0].value.to_dict("records")[0]["remaining_hours"] == 2.5
    assert requests == [{"remaining_hours": "0.00", "is_completed": True}]
