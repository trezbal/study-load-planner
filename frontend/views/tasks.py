"""A ZH-k és beadandók listázása a saját API eredménye alapján."""

from datetime import date

import httpx
import streamlit as st

from frontend.api_client import ApiClient


def render(client: ApiClient) -> None:
    """Jelenítsd meg a feladatokat olvasható táblázatban, frissítés gombbal."""
    st.title("Feladatok")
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
                    "Hátralévő órák", format="%.2f"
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
