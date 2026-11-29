"""A feladatlista ellenőrzése helyettesített HTTP-válaszokkal."""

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
        requests.append((url, timeout))
        return httpx.Response(
            200, json=responses.pop(0), request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    app = AppTest.from_function(task_page).run()

    assert not app.exception
    assert not app.error
    assert app.title[0].value == "Feladatok"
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
