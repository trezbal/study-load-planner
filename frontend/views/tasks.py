"""ZH-k és beadandók felvétele, listázása és módosítása a saját API segítségével."""

from datetime import date

import httpx
import streamlit as st

from frontend.api_client import MAINTENANCE_MESSAGE, ApiClient, is_maintenance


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
        if is_maintenance(error):
            st.error(MAINTENANCE_MESSAGE)
        elif error.response.status_code == 404:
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


def render_update_form(
    client: ApiClient, tasks: list[dict[str, int | str | bool]]
) -> None:
    """Töltsd be a kiválasztott feladat adatait, és beküldéskor módosítsd őket."""
    if not tasks:
        st.info("Még nincs módosítható feladat. Az Új feladat fülön vehetsz fel egyet.")
        return

    tasks_by_id = {task["id"]: task for task in tasks}
    updated_id = st.session_state.pop("task_updated_id", None)
    if updated_id in tasks_by_id:
        # Mentés után a kiválasztást és a mezőket is szinkronizáljuk a backenddel.
        updated_task = tasks_by_id[updated_id]
        st.session_state["task_update_select"] = updated_id
        st.session_state[f"task_update_hours_{updated_id}"] = float(updated_task["remaining_hours"])
        st.session_state[f"task_update_completed_{updated_id}"] = updated_task["is_completed"]
        st.success("A feladat módosítása sikerült.")

    # A választó az űrlapon kívül van, így váltáskor azonnal a megfelelő adatok látszanak.
    task_id = st.selectbox(
        "Módosítandó feladat",
        options=list(tasks_by_id),
        format_func=lambda value: (
            f"{tasks_by_id[value]['subject_name']} – {tasks_by_id[value]['title']} (#{value})"
        ),
        key="task_update_select",
    )
    task = tasks_by_id[task_id]
    with st.form("task_update"):
        remaining_hours = st.number_input(
            "Feladatra még szükséges idő (óra)",
            min_value=0.0, max_value=999999.99,
            value=float(task["remaining_hours"]), step=0.25, format="%.2f",
            key=f"task_update_hours_{task_id}",
            help="Becsüld meg, hány óra munka vagy felkészülés van még hátra.",
        )
        is_completed = st.checkbox(
            "A feladat elkészült", value=task["is_completed"],
            key=f"task_update_completed_{task_id}",
            help="Készre jelöléskor a mentés automatikusan 0-ra állítja a hátralévő időt.",
        )
        submitted = st.form_submit_button("Módosítás mentése", key="task_update_submit")

    if not submitted:
        return

    try:
        client.update_task(task_id, {
            "remaining_hours": "0.00" if is_completed else f"{remaining_hours:.2f}",
            "is_completed": is_completed,
        })
    except httpx.HTTPStatusError as error:
        if is_maintenance(error):
            st.error(MAINTENANCE_MESSAGE)
        elif error.response.status_code == 404:
            st.error("A feladat nem található. Frissítsd a listát.")
        elif error.response.status_code == 422:
            st.error("A megadott adatok hibásak. Ellenőrizd az űrlap mezőit.")
        else:
            st.error("A feladat jelenleg nem módosítható. Próbáld újra később.")
    except (httpx.RequestError, ValueError):
        st.error("A módosítás eredménye nem ellenőrizhető. Frissítsd a listát.")
    else:
        st.session_state["task_updated_id"] = task_id
        st.rerun()


def render_list(tasks: list[dict[str, int | str | bool]]) -> None:
    """Jelenítsd meg a már lekért feladatokat olvasható táblázatban."""
    try:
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
    """Külön füleken jelenítsd meg a listát, felvitelt és módosítást."""
    st.title("Feladatok")
    list_tab, create_tab, update_tab = st.tabs(["Lista", "Új feladat", "Módosítás"])
    # Előbb mentünk, így a Lista fülön már az újonnan lekért adatok jelennek meg.
    with create_tab:
        render_create_form(client)
    with list_tab:
        heading_column, refresh_column = st.columns([3, 2], vertical_alignment="center")
        with heading_column:
            st.subheader("ZH-k és beadandók")
        with refresh_column:
            st.button("Lista frissítése", key="tasks_refresh")

    try:
        tasks = client.list_tasks()
    except httpx.HTTPError:
        with list_tab:
            st.error("A feladatok nem tölthetők be. Próbáld újra a Lista frissítése gombbal.")
        with update_tab:
            st.info("A módosításhoz előbb frissítsd a feladatlistát a Lista fülön.")
    except ValueError:
        with list_tab:
            st.error("A feladatlista válasza nem feldolgozható. Próbáld újra később.")
        with update_tab:
            st.info("A módosításhoz előbb frissítsd a feladatlistát a Lista fülön.")
    else:
        with list_tab:
            render_list(tasks)
        with update_tab:
            render_update_form(client, tasks)
