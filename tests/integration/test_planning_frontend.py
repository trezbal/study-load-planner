"""A terheléstervezési űrlap és API-hívás ellenőrzése."""

from datetime import date

import httpx
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest


def planning_page():
    from frontend.api_client import ApiClient
    from frontend.views.planning import render

    render(ApiClient("http://test-backend", timeout=3))


@pytest.mark.parametrize("empty", [False, True])
def test_frontend_analyzes_only_after_form_submission(monkeypatch, empty):
    result = {
        "ordered_tasks": [] if empty else [{
            "task_id": 8, "deadline": "2026-12-17", "remaining_hours": "3.00",
            "importance": 2, "is_completed": False,
        }],
        "overdue_tasks": [],
        "deadlines": [] if empty else [{
            "deadline": "2026-12-17", "required_hours": "3.00",
            "available_hours": "42.50", "shortage_hours": "0", "task_hours": "3.00",
        }],
    }
    requests = []

    def fake_post(url, *, json, timeout):
        requests.append((url, json, timeout))
        return httpx.Response(200, json=result, request=httpx.Request("POST", url))

    def fake_get(url, *, timeout):
        return httpx.Response(
            200, json=[{"id": 8, "subject_name": "Programozás", "title": "Beadandó"}],
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(httpx, "get", fake_get)
    app = AppTest.from_function(planning_page).run()

    assert not app.exception
    assert app.title[0].value == "Terheléstervezés"
    assert app.date_input(key="planning_reference_date").value == date.today()
    assert app.number_input(key="planning_daily_capacity").value == 2.0
    assert requests == []

    app.date_input(key="planning_reference_date").set_value(date(2026, 12, 1))
    app.number_input(key="planning_daily_capacity").set_value(2.5)
    app.button(key="planning_submit").click().run()

    assert not app.exception
    assert not app.error
    assert requests == [(
        "http://test-backend/planning/analyze",
        {"reference_date": "2026-12-01", "daily_capacity_hours": "2.50"},
        3,
    )]
    if empty:
        assert not app.success
        assert not app.dataframe
        assert not app.get("vega_lite_chart")
        assert app.info[0].value == "Nincs befejezetlen feladat a terheléstervezéshez."
    else:
        assert app.success[0].value == "A számítás szerint a közelgő határidőkre elegendő idő jut."
        assert app.tabs[0].dataframe[0].value.to_dict("records") == [{
            "deadline": date(2026, 12, 17), "required_hours": 3.0,
            "tasks": "Programozás – Beadandó",
            "task_hours": 3.0,
            "status": "Esedékes",
            "available_hours": 42.5, "shortage_hours": 0.0,
        }]
        assert app.tabs[1].dataframe[0].value.to_dict("records")[0]["title"] == "Beadandó"
        assert app.tabs[2].info[0].value == "Nincs lejárt, befejezetlen feladat."
        assert len(app.get("vega_lite_chart")) == 1


@pytest.mark.parametrize("failure", ["timeout", 503, 422, "invalid-json"])
def test_frontend_handles_failed_planning_request(monkeypatch, failure):
    def fake_post(url, *, json, timeout):
        request = httpx.Request("POST", url)
        if failure == "timeout":
            raise httpx.ReadTimeout("private-connection-details", request=request)
        status = 200 if failure == "invalid-json" else failure
        return httpx.Response(status, text="private-connection-details", request=request)

    monkeypatch.setattr(httpx, "post", fake_post)
    app = AppTest.from_function(planning_page).run()
    app.date_input(key="planning_reference_date").set_value(date(2026, 12, 1))
    app.number_input(key="planning_daily_capacity").set_value(2.5)
    app.button(key="planning_submit").click().run()

    assert not app.exception
    assert not app.success
    assert len(app.error) == 1
    assert "private-connection-details" not in app.error[0].value
    assert app.date_input(key="planning_reference_date").value == date(2026, 12, 1)
    assert app.number_input(key="planning_daily_capacity").value == 2.5


def test_frontend_displays_overdue_tasks_shortages_and_backend_order(monkeypatch):
    ordered = [
        {"task_id": 9, "deadline": "2026-11-30", "remaining_hours": "2.00", "importance": 2},
        {"task_id": 5, "deadline": "2026-12-03", "remaining_hours": "4.00", "importance": 5},
        {"task_id": 3, "deadline": "2026-12-03", "remaining_hours": "3.00", "importance": 1},
        {"task_id": 1, "deadline": "2026-12-04", "remaining_hours": "15.00", "importance": 3},
    ]
    overdue = ordered[:1]
    ordered = ordered[1:]
    result = {
        "ordered_tasks": ordered,
        "overdue_tasks": overdue,
        "deadlines": [
            {"deadline": "2026-12-03", "required_hours": "7.00", "available_hours": "3.00", "shortage_hours": "4.00", "task_hours": "7.00"},
            {"deadline": "2026-12-04", "required_hours": "22.00", "available_hours": "4.00", "shortage_hours": "18.00", "task_hours": "15.00"},
        ],
    }
    details = [
        {"id": 3, "subject_name": "Programozás", "title": "Másik ZH"},
        {"id": 5, "subject_name": "Programozás", "title": "Sürgős beadandó"},
        {"id": 9, "subject_name": "Matematika", "title": "Lejárt ZH"},
        {"id": 1, "subject_name": "Matematika", "title": "Nagy beadandó"},
    ]

    def fake_post(url, *, json, timeout):
        return httpx.Response(200, json=result, request=httpx.Request("POST", url))

    def fake_get(url, *, timeout):
        return httpx.Response(200, json=details, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(httpx, "get", fake_get)
    app = AppTest.from_function(planning_page).run()
    app.date_input(key="planning_reference_date").set_value(date(2026, 12, 1))
    app.number_input(key="planning_daily_capacity").set_value(1.0)
    app.button(key="planning_submit").click().run()

    assert not app.exception
    assert not app.error
    assert not app.success
    assert [warning.value for warning in app.warning] == [
        "Van 1 lejárt, befejezetlen feladatod a kezdő dátumhoz képest.",
        "A számítás szerint legalább egy közelgő határidőig nincs elegendő tanulási idő.",
    ]
    loads = app.tabs[0].dataframe[0].value
    assert loads["shortage_hours"].tolist() == [4.0, 18.0]
    assert loads["task_hours"].tolist() == [7.0, 15.0]
    assert loads["required_hours"].tolist() == [7.0, 22.0]
    assert loads["status"].tolist() == ["Esedékes", "Esedékes"]
    assert app.tabs[0].dataframe[0].value["tasks"].tolist() == [
        "Programozás – Sürgős beadandó; Programozás – Másik ZH",
        "Matematika – Nagy beadandó",
    ]
    ordered_rows = app.tabs[1].dataframe[0].value
    assert ordered_rows["title"].tolist() == ["Sürgős beadandó", "Másik ZH", "Nagy beadandó"]
    assert ordered_rows["position"].tolist() == [1, 2, 3]
    assert app.tabs[2].label == "Lejárt feladatok (1)"
    assert app.tabs[2].dataframe[0].value["title"].tolist() == ["Lejárt ZH"]
    assert len(app.get("vega_lite_chart")) == 1


def test_frontend_keeps_analysis_when_task_names_cannot_be_loaded(monkeypatch):
    result = {
        "ordered_tasks": [{
            "task_id": 8, "deadline": "2026-12-17", "remaining_hours": "3.00",
            "importance": 2, "is_completed": False,
        }],
        "overdue_tasks": [],
        "deadlines": [{
            "deadline": "2026-12-17", "required_hours": "3.00",
            "available_hours": "42.50", "shortage_hours": "0", "task_hours": "3.00",
        }],
    }

    def fake_post(url, *, json, timeout):
        return httpx.Response(200, json=result, request=httpx.Request("POST", url))

    def fake_get(url, *, timeout):
        return httpx.Response(503, text="private-connection-details", request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(httpx, "get", fake_get)
    app = AppTest.from_function(planning_page).run()
    app.button(key="planning_submit").click().run()

    assert not app.exception
    assert not app.error
    assert len(app.warning) == 1
    assert "private-connection-details" not in app.warning[0].value
    assert app.tabs[1].dataframe[0].value["title"].tolist() == ["Feladat #8"]
    assert app.tabs[0].dataframe[0].value["tasks"].tolist() == ["Feladat #8"]
    assert len(app.get("vega_lite_chart")) == 1


@pytest.mark.parametrize("only_overdue", [False, True])
def test_frontend_distinguishes_overdue_work_from_upcoming_shortages(monkeypatch, only_overdue):
    chart_specs = []
    original_altair_chart = st.altair_chart

    def capture_chart(chart, **kwargs):
        chart_specs.append(chart.to_dict())
        return original_altair_chart(chart, **kwargs)

    monkeypatch.setattr(st, "altair_chart", capture_chart)
    overdue = [{
        "task_id": 9, "deadline": "2026-11-30", "remaining_hours": "2.00",
        "importance": 2, "is_completed": False,
    }]
    ordered = []
    deadlines = []
    if not only_overdue:
        ordered.append({
            "task_id": 5, "deadline": "2026-12-02", "remaining_hours": "1.00",
            "importance": 1, "is_completed": False,
        })
        deadlines.append({
            "deadline": "2026-12-02", "required_hours": "1.00",
            "available_hours": "4.00", "shortage_hours": "0", "task_hours": "1.00",
        })
    result = {"ordered_tasks": ordered, "overdue_tasks": overdue, "deadlines": deadlines}

    def fake_post(url, *, json, timeout):
        return httpx.Response(200, json=result, request=httpx.Request("POST", url))

    def fake_get(url, *, timeout):
        return httpx.Response(200, json=[], request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(httpx, "get", fake_get)
    app = AppTest.from_function(planning_page).run()
    app.date_input(key="planning_reference_date").set_value(date(2026, 12, 2))
    app.number_input(key="planning_daily_capacity").set_value(4.0)
    app.button(key="planning_submit").click().run()

    assert not app.exception
    assert not app.error
    assert [warning.value for warning in app.warning] == [
        "Van 1 lejárt, befejezetlen feladatod a kezdő dátumhoz képest."
    ]
    if only_overdue:
        assert not app.success
        assert app.info[0].value == "Nincs a kezdő dátumtól esedékes, befejezetlen feladat."
        assert not app.get("vega_lite_chart")
        assert "Nincs közelgő határidő a diagramhoz." in [info.value for info in app.info]
        assert not app.tabs[0].dataframe
        assert chart_specs == []
        assert not app.tabs[1].dataframe
        assert app.tabs[1].info[0].value == "Nincs közelgő feladat a javasolt sorrendhez."
    else:
        assert app.success[0].value == "A számítás szerint a közelgő határidőkre elegendő idő jut."
        rows = app.tabs[0].dataframe[0].value.to_dict("records")
        assert rows[0]["required_hours"] == 1.0
        assert rows[0]["task_hours"] == 1.0
        assert rows[0]["shortage_hours"] == 0.0
        assert rows[0]["status"] == "Esedékes"
        assert app.tabs[1].dataframe[0].value["title"].tolist() == ["Feladat #5"]
        assert app.tabs[1].dataframe[0].value["position"].tolist() == [1]
        assert len(chart_specs) == 1
        spec = chart_specs[0]
        assert [tooltip["field"] for tooltip in spec["encoding"]["tooltip"]] == [
            "deadline", "tasks", "kind", "hours"
        ]
        # A kezdőnap határideje még látszik, a lejárt határidő már nem kerül a diagramra.
        assert spec["data"]["values"] == [
            {"deadline": "2026.12.02.", "tasks": "Feladat #5", "kind": "Összes szükséges idő", "hours": 1.0},
            {"deadline": "2026.12.02.", "tasks": "Feladat #5", "kind": "Rendelkezésre álló idő", "hours": 4.0},
        ]
