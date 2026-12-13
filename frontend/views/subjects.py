"""Tantárgyak felvétele, módosítása és listázása a saját API segítségével."""

import httpx
import streamlit as st

from frontend.api_client import MAINTENANCE_MESSAGE, ApiClient, is_maintenance


def render_create_form(client: ApiClient) -> None:
    """Az új tantárgyat csak az űrlap beküldésekor mentsd el."""
    if st.session_state.pop("subject_create_success", False):
        st.session_state["subject_create_name"] = ""
        st.success("A tantárgy mentése sikerült.")

    with st.form("subject_create"):
        name = st.text_input("Tantárgy neve", max_chars=200, key="subject_create_name")
        submitted = st.form_submit_button("Tantárgy mentése", key="subject_create_submit")

    if not submitted:
        return

    name = name.strip()
    if not name:
        st.error("Add meg a tantárgy nevét.")
        return

    try:
        client.create_subject(name)
    except httpx.HTTPStatusError as error:
        if is_maintenance(error):
            st.error(MAINTENANCE_MESSAGE)
        elif error.response.status_code == 422:
            st.error("A tantárgy neve 1–200 karakter hosszú lehet.")
        else:
            st.error("A tantárgy jelenleg nem menthető. Próbáld újra később.")
    except (httpx.RequestError, ValueError):
        st.error(
            "A mentés eredménye nem ellenőrizhető. "
            "Nézd meg a tantárgylistát, mielőtt újra elküldöd."
        )
    else:
        st.session_state["subject_create_success"] = True
        st.rerun()


def render_update_form(client: ApiClient, subjects: list[dict[str, int | str]]) -> bool:
    """Válassz tantárgyat, és sikeres átnevezéskor jelezd a lista frissítését."""
    subject_names = {subject["id"]: subject["name"] for subject in subjects}
    updated_id = st.session_state.pop("subject_updated_id", None)
    if updated_id in subject_names:
        # Az ID ugyanaz maradt, de a böngészőben tárolt feliratot is frissíteni kell.
        st.session_state["subject_update_select"] = updated_id
        st.session_state[f"subject_update_name_{updated_id}"] = ""

    # A választás az űrlapon kívül van, így azonnal betölti a kiválasztott nevet.
    subject_id = st.selectbox(
        "Módosítandó tantárgy",
        options=list(subject_names),
        format_func=lambda value: f"{subject_names[value]} (#{value})",
        key="subject_update_select",
    )
    name_key = f"subject_update_name_{subject_id}"
    if name_key not in st.session_state:
        st.session_state[name_key] = subject_names[subject_id]

    with st.form("subject_update"):
        name = st.text_input(
            "Új tantárgynév",
            max_chars=200,
            key=name_key,
        )
        submitted = st.form_submit_button(
            "Módosítás mentése", key="subject_update_submit"
        )

    if not submitted:
        return False

    name = name.strip()
    if not name:
        st.error("Add meg a tantárgy nevét.")
        return False

    try:
        client.update_subject(subject_id, name)
    except httpx.HTTPStatusError as error:
        if is_maintenance(error):
            st.error(MAINTENANCE_MESSAGE)
        elif error.response.status_code == 404:
            st.error("A tantárgy nem található. Frissítsd a listát.")
        elif error.response.status_code == 422:
            st.error("A tantárgy neve 1–200 karakter hosszú lehet.")
        else:
            st.error("A tantárgy jelenleg nem módosítható. Próbáld újra később.")
    except (httpx.RequestError, ValueError):
        st.error("A módosítás eredménye nem ellenőrizhető. Frissítsd a listát.")
    else:
        st.session_state["subject_updated_id"] = subject_id
        return True

    return False


def render(client: ApiClient) -> None:
    """Külön füleken jelenítsd meg a listát, felvitelt és módosítást."""
    st.title("Tantárgyak")
    list_tab, create_tab, update_tab = st.tabs(["Lista", "Új tantárgy", "Módosítás"])

    # Mentés után kérjük le az adatokat, így a Lista fül már az új adatot mutatja.
    with create_tab:
        render_create_form(client)

    with list_tab:
        heading_column, refresh_column = st.columns([3, 2], vertical_alignment="center")
        with heading_column:
            st.subheader("Felvett tantárgyak")
        with refresh_column:
            st.button("Lista frissítése", key="subjects_refresh")

    with update_tab:
        # Az üzenetet megőrizzük a mentés utáni újrafuttatásig, és egyszer mutatjuk.
        if st.session_state.pop("subject_update_success", False):
            st.success("A tantárgy módosítása sikerült.")

    try:
        subjects = client.list_subjects()
        with update_tab:
            if subjects:
                if render_update_form(client, subjects):
                    st.session_state["subject_update_success"] = True
                    # A legördülő is újra elkészül a frissen lekért nevekből.
                    st.rerun()
            else:
                st.info("Még nincs módosítható tantárgy. Az Új tantárgy fülön vehetsz fel egyet.")
    except httpx.HTTPError:
        with list_tab:
            st.error("A tantárgyak nem tölthetők be. Próbáld újra a Lista frissítése gombbal.")
        with update_tab:
            st.info("A módosításhoz előbb frissítsd a tantárgylistát a Lista fülön.")
    except ValueError:
        with list_tab:
            st.error("A tantárgylista válasza nem feldolgozható. Próbáld újra később.")
        with update_tab:
            st.info("A módosításhoz előbb frissítsd a tantárgylistát a Lista fülön.")
    else:
        with list_tab:
            if subjects:
                st.dataframe(
                    subjects,
                    column_config={"name": "Tantárgy", "id": "Azonosító"},
                    column_order=["name", "id"],
                    hide_index=True,
                    width="stretch",
                )
                st.caption(f"Összesen: {len(subjects)} tantárgy")
            else:
                st.info("Még nincs felvett tantárgy.")
