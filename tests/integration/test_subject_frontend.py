"""A Streamlit tantárgykezelés ellenőrzése helyettesített HTTP-válaszokkal."""

from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[2] / "frontend" / "app.py"


@pytest.fixture(autouse=True)
def frontend_environment(monkeypatch):
    monkeypatch.setenv("BACKEND_URL", "http://test-backend")
    monkeypatch.setenv("HTTP_TIMEOUT_SECONDS", "3")


def test_frontend_displays_subjects_and_refreshes(monkeypatch):
    responses = [
        [{"id": 2, "name": "Adatbázisok"}, {"id": 1, "name": "Programozás"}],
        [{"id": 1, "name": "Programozás II."}],
    ]
    requests = []

    def fake_get(url, *, timeout):
        requests.append((url, timeout))
        return httpx.Response(
            200, json=responses.pop(0), request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    app = AppTest.from_file(str(APP_PATH)).run()

    assert not app.exception
    assert not app.error
    assert len(app.sidebar.get("page_link")) == 3
    assert app.sidebar.title[0].value == "Tanulási terheléstervező"
    assert app.title[0].value == "Tantárgyak"
    assert [tab.label for tab in app.tabs] == ["Lista", "Új tantárgy", "Módosítás"]
    assert len(app.tabs[0].dataframe) == 1
    assert not app.tabs[0].text_input
    assert len(app.tabs[1].text_input) == 1
    assert len(app.tabs[2].selectbox) == 1
    assert app.dataframe[0].value.to_dict("records") == [
        {"id": 2, "name": "Adatbázisok"}, {"id": 1, "name": "Programozás"}
    ]

    app.button(key="subjects_refresh").click().run()

    assert not app.exception
    assert app.dataframe[0].value.to_dict("records") == [
        {"id": 1, "name": "Programozás II."}
    ]
    assert requests == [("http://test-backend/subjects", 3.0)] * 2


def test_frontend_explains_empty_subject_list(monkeypatch):
    def fake_get(url, *, timeout):
        return httpx.Response(200, json=[], request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_get)
    app = AppTest.from_file(str(APP_PATH)).run()

    assert not app.exception
    assert not app.error
    assert not app.dataframe
    assert not app.selectbox
    assert app.info[0].value == "Még nincs felvett tantárgy."


@pytest.mark.parametrize("failure", ["timeout", "http-error", "invalid-json"])
def test_frontend_handles_unavailable_or_invalid_response(monkeypatch, failure):
    def fake_get(url, *, timeout):
        request = httpx.Request("GET", url)
        if failure == "timeout":
            raise httpx.ConnectTimeout("private-connection-details", request=request)
        if failure == "http-error":
            return httpx.Response(503, text="private-connection-details", request=request)
        return httpx.Response(200, text="not-json", request=request)

    monkeypatch.setattr(httpx, "get", fake_get)
    app = AppTest.from_file(str(APP_PATH)).run()

    assert not app.exception
    assert len(app.error) == 1
    assert not app.dataframe
    assert "private-connection-details" not in app.error[0].value


def test_frontend_creates_subject_and_updates_list(monkeypatch):
    subjects = []
    requests = []

    def fake_get(url, *, timeout):
        return httpx.Response(
            200, json=subjects, request=httpx.Request("GET", url)
        )

    def fake_post(url, *, json, timeout):
        requests.append((url, json, timeout))
        subject = {"id": 1, "name": json["name"]}
        subjects.append(subject)
        return httpx.Response(
            201, json=subject, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "post", fake_post)
    app = AppTest.from_file(str(APP_PATH)).run()
    assert requests == []

    app.text_input[0].set_value("  Programozás  ")
    app.button(key="subject_create_submit").click().run()

    assert not app.exception
    assert not app.error
    assert app.success[0].value == "A tantárgy mentése sikerült."
    assert app.text_input(key="subject_create_name").value == ""
    assert app.dataframe[0].value.to_dict("records") == [
        {"id": 1, "name": "Programozás"}
    ]
    app.button(key="subjects_refresh").click().run()
    assert requests == [
        ("http://test-backend/subjects", {"name": "Programozás"}, 3.0)
    ]


@pytest.mark.parametrize(
    ("name", "maintenance"), [("   ", False), ("Programozás", False), ("Programozás", True)]
)
def test_frontend_preserves_input_when_subject_cannot_be_saved(monkeypatch, name, maintenance):
    requests = []

    def fake_get(url, *, timeout):
        return httpx.Response(200, json=[], request=httpx.Request("GET", url))

    def fake_post(url, *, json, timeout):
        requests.append(json)
        return httpx.Response(
            503, text="private-connection-details", request=httpx.Request("POST", url),
            headers={"X-Maintenance-Mode": "true"} if maintenance else {},
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "post", fake_post)
    app = AppTest.from_file(str(APP_PATH)).run()
    app.text_input[0].set_value(name)
    app.button(key="subject_create_submit").click().run()

    assert not app.exception
    assert not app.success
    assert len(app.error) == 1
    assert app.text_input[0].value == name
    if name.strip():
        assert requests == [{"name": name}]
        if maintenance:
            assert app.error[0].value == "Az alkalmazás karbantartás alatt áll. Próbáld újra később."
        else:
            assert app.error[0].value == "A tantárgy jelenleg nem menthető. Próbáld újra később."
    else:
        assert requests == []
        assert app.error[0].value == "Add meg a tantárgy nevét."


def test_frontend_updates_selected_subject_and_refreshes_list(monkeypatch):
    subjects = [
        {"id": 2, "name": "Adatbázisok"},
        {"id": 7, "name": "Programozás"},
    ]
    requests = []

    def fake_get(url, *, timeout):
        return httpx.Response(200, json=subjects, request=httpx.Request("GET", url))

    def fake_patch(url, *, json, timeout):
        requests.append((url, json, timeout))
        subjects[1]["name"] = json["name"]
        return httpx.Response(
            200, json=subjects[1], request=httpx.Request("PATCH", url)
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "patch", fake_patch)
    app = AppTest.from_file(str(APP_PATH)).run()
    assert app.text_input(key="subject_update_name_2").value == "Adatbázisok"

    app.selectbox(key="subject_update_select").select(7).run()
    assert not app.exception
    assert app.text_input(key="subject_update_name_7").value == "Programozás"
    assert requests == []

    app.text_input(key="subject_update_name_7").set_value("  Programozás II.  ")
    app.button(key="subject_update_submit").click().run()

    assert not app.exception
    assert not app.error
    assert app.success[0].value == "A tantárgy módosítása sikerült."
    assert app.text_input(key="subject_update_name_7").value == ""
    assert app.selectbox(key="subject_update_select").value == 7
    assert app.selectbox(key="subject_update_select").options == [
        "Adatbázisok (#2)", "Programozás II. (#7)"
    ]
    # A böngésző kijelzett értékét is frissíteni kell, nem elég az opciólista.
    assert app.selectbox(key="subject_update_select").proto.set_value
    assert app.selectbox(key="subject_update_select").proto.raw_value == "Programozás II. (#7)"
    assert app.dataframe[0].value.to_dict("records") == [
        {"id": 2, "name": "Adatbázisok"},
        {"id": 7, "name": "Programozás II."},
    ]
    app.button(key="subjects_refresh").click().run()
    assert not app.exception
    assert app.text_input(key="subject_update_name_7").value == ""
    assert requests == [
        ("http://test-backend/subjects/7", {"name": "Programozás II."}, 3.0)
    ]


@pytest.mark.parametrize(
    ("name", "failure", "message"),
    [
        ("   ", None, "Add meg a tantárgy nevét."),
        ("Új név", 404, "A tantárgy nem található. Frissítsd a listát."),
        ("Új név", 503, "A tantárgy jelenleg nem módosítható. Próbáld újra később."),
        ("Új név", "maintenance", "Az alkalmazás karbantartás alatt áll. Próbáld újra később."),
        (
            "Új név", "timeout",
            "A módosítás eredménye nem ellenőrizhető. Frissítsd a listát.",
        ),
    ],
)
def test_frontend_handles_failed_subject_update(monkeypatch, name, failure, message):
    subjects = [{"id": 7, "name": "Programozás"}]
    requests = []

    def fake_get(url, *, timeout):
        return httpx.Response(200, json=subjects, request=httpx.Request("GET", url))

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
    app = AppTest.from_file(str(APP_PATH)).run()
    app.text_input(key="subject_update_name_7").set_value(name)
    app.button(key="subject_update_submit").click().run()

    assert not app.exception
    assert not app.success
    assert len(app.error) == 1
    assert app.error[0].value == message
    assert app.text_input(key="subject_update_name_7").value == name
    assert app.dataframe[0].value.to_dict("records") == subjects
    assert requests == ([{"name": name}] if name.strip() else [])
