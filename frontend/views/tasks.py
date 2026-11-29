"""ZH-k és beadandók felvétele és listázása a saját API segítségével."""

from datetime import date

import httpx
import streamlit as st

from frontend.api_client import ApiClient


def render_create_form(client: ApiClient) -> None:
    """Töltsd be a tantárgyakat, és beküldéskor mentsd el az új feladatot."""
    try:
        subjects = client.list_subjects()
    except httpx.HTTPError:
        st.error("A tantárgyak nem tölthetők be az űrlaphoz. Frissítsd az oldalt később.")
        return
    except ValueError:
        st.error("A tantárgylista válasza nem feldolgozható. Próbáld újra később.")
        return

    if not subjects:
        st.info("Feladat felvitele előtt vegyél fel egy tantárgyat a Tantárgyak oldalon.")
        return

    subject_names = {subject["id"]: subject["name"] for subject in subjects}
    task_types = {"zh": "ZH", "beadando": "Beadandó"}

    if st.session_state.pop("task_create_success", False):
        # A mezőket az újrafuttatáskor, a widgetek létrehozása előtt állítjuk vissza.
        st.session_state.update({
            "task_create_subject": next(iter(subject_names)),
            "task_create_title": "",
            "task_create_type": "zh",
            "task_create_deadline": date.today(),
            "task_create_hours": 1.0,
            "task_create_importance": 1,
        })
        st.success("A feladat mentése sikerült.")

    with st.form("task_create"):
        subject_id = st.selectbox(
            "Tantárgy",
            options=list(subject_names),
            format_func=lambda value: f"{subject_names[value]} (#{value})",
            key="task_create_subject",
        )
        title = st.text_input("Feladat címe", max_chars=200, key="task_create_title")

        type_column, deadline_column = st.columns(2)
        with type_column:
            task_type = st.selectbox(
                "Típus", options=list(task_types),
                format_func=lambda value: task_types[value], key="task_create_type",
            )
        with deadline_column:
            deadline = st.date_input("Határidő", key="task_create_deadline")

        hours_column, importance_column = st.columns(2)
        with hours_column:
            remaining_hours = st.number_input(
                "Feladatra még szükséges idő (óra)", min_value=0.0, max_value=999999.99,
                value=1.0, step=0.25, format="%.2f", key="task_create_hours",
                help=(
                    "Becsüld meg, hány óra kell még a feladat befejezéséhez "
                    "vagy a ZH-ra való felkészüléshez."
                ),
            )
        with importance_column:
            importance = st.number_input(
                "Fontosság (1–5)", min_value=1, max_value=5,
                value=1, step=1, key="task_create_importance",
            )
        submitted = st.form_submit_button("Feladat mentése", key="task_create_submit")

    if not submitted:
        return

    title = title.strip()
    if not title:
        st.error("Add meg a feladat címét.")
        return

    data = {
        "subject_id": subject_id,
        "title": title,
        "task_type": task_type,
        "deadline": deadline.isoformat(),
        "remaining_hours": f"{remaining_hours:.2f}",
        "importance": importance,
    }
    try:
        client.create_task(data)
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 404:
            st.error("A kiválasztott tantárgy nem található. Frissítsd az oldalt.")
        elif error.response.status_code == 422:
            st.error("A megadott adatok hibásak. Ellenőrizd az űrlap mezőit.")
        else:
            st.error("A feladat jelenleg nem menthető. Próbáld újra később.")
    except (httpx.RequestError, ValueError):
        st.error(
            "A mentés eredménye nem ellenőrizhető. "
            "Nézd meg a feladatlistát, mielőtt újra elküldöd."
        )
    else:
        st.session_state["task_create_success"] = True
        st.rerun()


def render_list(client: ApiClient) -> None:
    """Jelenítsd meg a feladatokat olvasható táblázatban, frissítés gombbal."""
    heading_column, refresh_column = st.columns([3, 2], vertical_alignment="center")
    with heading_column:
        st.subheader("ZH-k és beadandók")
    with refresh_column:
        st.button("Lista frissítése", key="tasks_refresh")

    try:
        tasks = client.list_tasks()
        # A JSON dátumot és óraszámot szövegként adja vissza; a táblázatban
        # valódi dátum és szám kell a megfelelő megjelenítéshez és rendezéshez.
        rows = [
            {
                **task,
                "task_type": {"zh": "ZH", "beadando": "Beadandó"}.get(
                    task["task_type"], task["task_type"]
                ),
                "deadline": date.fromisoformat(task["deadline"]),
                "remaining_hours": float(task["remaining_hours"]),
            }
            for task in tasks
        ]
    except httpx.HTTPError:
        st.error("A feladatok nem tölthetők be. Próbáld újra a Lista frissítése gombbal.")
    except ValueError:
        st.error("A feladatlista válasza nem feldolgozható. Próbáld újra később.")
    else:
        if not rows:
            st.info("Még nincs felvett feladat.")
            return

        st.dataframe(
            rows,
            column_config={
                "id": None,
                "subject_id": None,
                "subject_name": "Tantárgy",
                "title": "Feladat",
                "task_type": "Típus",
                "deadline": st.column_config.DateColumn("Határidő", format="YYYY.MM.DD."),
                "remaining_hours": st.column_config.NumberColumn(
                    "Hátralévő idő (óra)", format="%.2f"
                ),
                "importance": st.column_config.NumberColumn("Fontosság", format="%d"),
                "is_completed": st.column_config.CheckboxColumn("Kész"),
            },
            column_order=[
                "subject_name", "title", "task_type", "deadline",
                "remaining_hours", "importance", "is_completed",
            ],
            hide_index=True,
            width="stretch",
        )
        st.caption(f"Összesen: {len(tasks)} feladat")


def render(client: ApiClient) -> None:
    """Külön fülön jelenítsd meg a feladatlistát és az új feladat űrlapját."""
    st.title("Feladatok")
    list_tab, create_tab = st.tabs(["Lista", "Új feladat"])
    # Előbb mentünk, így a Lista fülön már az újonnan lekért adatok jelennek meg.
    with create_tab:
        render_create_form(client)
    with list_tab:
        render_list(client)
