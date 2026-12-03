"""Terheléselemzés indítása, eredménytáblázatok és diagram megjelenítése."""

from datetime import date

import altair as alt
import httpx
import streamlit as st

from frontend.api_client import ApiClient


def render_task_table(
    tasks: list[dict[str, int | str | bool]],
    task_details: dict[int, dict[str, int | str | bool]],
) -> None:
    """A backend sorrendjét megtartva egészítsd ki a feladatokat a nevükkel."""
    rows = []
    for position, task in enumerate(tasks, start=1):
        details = task_details.get(task["task_id"], {})
        rows.append({
            "position": position,
            "subject_name": details.get("subject_name", "—"),
            "title": details.get("title", f"Feladat #{task['task_id']}"),
            "deadline": date.fromisoformat(task["deadline"]),
            "remaining_hours": float(task["remaining_hours"]),
            "importance": task["importance"],
        })
    st.dataframe(
        rows,
        column_config={
            "position": st.column_config.NumberColumn("Sorrend", format="%d"),
            "subject_name": "Tantárgy",
            "title": "Feladat",
            "deadline": st.column_config.DateColumn("Határidő", format="YYYY.MM.DD."),
            "remaining_hours": st.column_config.NumberColumn(
                "Hátralévő idő (óra)", format="%.2f"
            ),
            "importance": st.column_config.NumberColumn("Fontosság", format="%d"),
        },
        hide_index=True,
        width="stretch",
    )


def render_deadlines(
    deadlines: list[dict[str, int | str | bool]],
    tasks: list[dict[str, int | str | bool]],
    task_details: dict[int, dict[str, int | str | bool]],
    reference_date: date,
) -> None:
    """Mutasd meg az esedékes feladatokat és a határidőig összesített órákat."""
    if not deadlines:
        st.info("Nincs közelgő határidő a diagramhoz.")
        return

    labels_by_deadline = {}
    for task in tasks:
        details = task_details.get(task["task_id"], {})
        title = details.get("title", f"Feladat #{task['task_id']}")
        subject = details.get("subject_name")
        label = f"{subject} – {title}" if subject else title
        labels_by_deadline.setdefault(task["deadline"], []).append(label)

    rows = [{
        "deadline": date.fromisoformat(load["deadline"]),
        "status": "🔴 Lejárt" if date.fromisoformat(load["deadline"]) < reference_date else "Esedékes",
        "tasks": "; ".join(labels_by_deadline.get(load["deadline"], [])),
        "task_hours": float(load["task_hours"]),
        "required_hours": float(load["required_hours"]),
        "available_hours": float(load["available_hours"]),
        "shortage_hours": float(load["shortage_hours"]),
    } for load in deadlines]
    st.caption(
        "A feladatnevek az adott napon esedékes feladatokat jelölik. "
        "A Felkészüléshez szükséges idő csak ezek ideje, az Összes szükséges idő pedig "
        "a kezdő dátumtól addig esedékes összes feladaté. A lejártak kimaradnak."
    )
    st.dataframe(
        rows,
        column_config={
            "deadline": st.column_config.DateColumn("Határidő", format="YYYY.MM.DD."),
            "status": st.column_config.TextColumn(
                "Állapot", help="A megadott kezdő dátumhoz viszonyítva."
            ),
            "tasks": st.column_config.TextColumn("Esedékes feladatok", width="large"),
            "task_hours": st.column_config.NumberColumn("Felkészüléshez szükséges idő (óra)", format="%.2f"),
            "required_hours": st.column_config.NumberColumn(
                "Összes szükséges idő (óra)", format="%.2f",
                help="Számonkérés napjáig felkészüléshez szükséges összes idő",
            ),
            "available_hours": st.column_config.NumberColumn("Rendelkezésre álló idő (óra)", format="%.2f"),
            "shortage_hours": st.column_config.NumberColumn("Időhiány (óra)", format="%.2f"),
        },
        hide_index=True,
        width="stretch",
    )
    upcoming_rows = [row for row in rows if row["deadline"] >= reference_date]
    if not upcoming_rows:
        st.info("Nincs közelgő határidő a diagramhoz.")
        return

    st.caption(
        "A diagram csak a kezdő dátumtól esedékes határidőket mutatja. "
        "Vidd az egeret egy oszlop fölé a hozzá tartozó feladatok megtekintéséhez."
    )
    chart_rows = []
    for row in upcoming_rows:
        for kind, field in [("Összes szükséges idő", "required_hours"), ("Rendelkezésre álló idő", "available_hours")]:
            chart_rows.append({
                "deadline": row["deadline"].strftime("%Y.%m.%d."),
                "tasks": row["tasks"],
                "kind": kind,
                "hours": row[field],
            })
    chart = alt.Chart(alt.Data(values=chart_rows)).mark_bar().encode(
        x=alt.X("deadline:N", title="Határidő", sort=None, axis=alt.Axis(labelAngle=-35)),
        xOffset=alt.XOffset("kind:N", sort=["Összes szükséges idő", "Rendelkezésre álló idő"]),
        y=alt.Y("hours:Q", title="Összesített idő (óra)"),
        color=alt.Color(
            "kind:N", title=None,
            scale=alt.Scale(
                domain=["Összes szükséges idő", "Rendelkezésre álló idő"], range=["#e69f00", "#0072b2"]
            ),
            legend=alt.Legend(orient="bottom"),
        ),
        tooltip=[
            alt.Tooltip("deadline:N", title="Határidő"),
            alt.Tooltip("tasks:N", title="Aznap esedékes feladatok"),
            alt.Tooltip("kind:N", title="Időtípus"),
            alt.Tooltip("hours:Q", title="Összesített idő (óra)", format=".2f"),
        ],
    )
    st.altair_chart(chart, width="stretch")


def render_results(
    client: ApiClient,
    result: dict[str, list[dict[str, int | str | bool]]],
    reference_date: date,
) -> None:
    """Jelenítsd meg a számítás eredményét, a kész feladatok nélkül."""
    if not result["ordered_tasks"] and not result["overdue_tasks"]:
        st.info("Nincs befejezetlen feladat a terheléstervezéshez.")
        return

    # A számítás csak azonosítókat ad vissza; a neveket külön API-hívásból kapjuk.
    try:
        task_details = {task["id"]: task for task in client.list_tasks()}
    except (httpx.HTTPError, ValueError):
        task_details = {}
        st.warning("A feladatnevek nem tölthetők be; a feladatok azonosítóval jelennek meg.")

    st.subheader("Eredmény")
    overdue_count = len(result["overdue_tasks"])
    if overdue_count:
        st.warning(f"Van {overdue_count} lejárt, befejezetlen feladatod a kezdő dátumhoz képest.")

    upcoming_deadlines = [
        load for load in result["deadlines"]
        if date.fromisoformat(load["deadline"]) >= reference_date
    ]
    if not upcoming_deadlines:
        st.info("Nincs a kezdő dátumtól esedékes, befejezetlen feladat.")
    elif any(float(load["shortage_hours"]) > 0 for load in upcoming_deadlines):
        st.warning("A számítás szerint legalább egy közelgő határidőig nincs elegendő tanulási idő.")
    else:
        st.success("A számítás szerint a közelgő határidőkre elegendő idő jut.")

    load_tab, ordered_tab, overdue_tab = st.tabs([
        "Terhelés határidőnként", "Feladatok sorrendje",
        f"Lejárt feladatok ({len(result['overdue_tasks'])})",
    ])
    with load_tab:
        render_deadlines(result["deadlines"], result["ordered_tasks"], task_details, reference_date)
    with ordered_tab:
        upcoming_tasks = [
            task for task in result["ordered_tasks"]
            if date.fromisoformat(task["deadline"]) >= reference_date
        ]
        if upcoming_tasks:
            st.caption(
                "A kezdő dátumtól esedékes feladatok határidő szerint rendezve; "
                "azonos határidőnél a fontosabb feladat kerül előre."
            )
            render_task_table(upcoming_tasks, task_details)
        else:
            st.info("Nincs közelgő feladat a javasolt sorrendhez.")
    with overdue_tab:
        if result["overdue_tasks"]:
            st.caption("A kezdő dátum előtti határidejű, még befejezetlen feladatok.")
            render_task_table(result["overdue_tasks"], task_details)
        else:
            st.info("Nincs lejárt, befejezetlen feladat.")


def render(client: ApiClient) -> None:
    """Az űrlap beküldésekor hívd meg a terheléselemző végpontot."""
    st.title("Terheléstervezés")
    st.write("Ellenőrizd, hogy a feladataid beleférnek-e a rendelkezésre álló tanulási időbe.")

    with st.form("planning_analyze"):
        reference_date = st.date_input(
            "Kezdő dátum", value=date.today(), key="planning_reference_date"
        )
        daily_capacity = st.number_input(
            "Napi tanulási keret (óra)",
            min_value=0.01, value=2.0, step=0.25, format="%.2f",
            key="planning_daily_capacity",
            help="Naponta összesen ennyi órát tudsz a feladataidra fordítani.",
        )
        st.caption("A számítás minden napot figyelembe vesz, a kezdőnapot és a határidő napját is.")
        submitted = st.form_submit_button(
            "Terhelés kiszámítása", key="planning_submit"
        )

    if not submitted:
        return
    if reference_date is None:
        st.error("Add meg a kezdő dátumot.")
        return

    data = {
        "reference_date": reference_date.isoformat(),
        "daily_capacity_hours": f"{daily_capacity:.2f}",
    }
    try:
        result = client.analyze_planning(data)
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 422:
            st.error("Ellenőrizd a kezdő dátumot és a pozitív napi tanulási keretet.")
        else:
            st.error("A terhelés jelenleg nem számítható ki. Próbáld újra később.")
    except httpx.RequestError:
        st.error("A terhelés jelenleg nem számítható ki. Próbáld újra később.")
    except ValueError:
        st.error("A terheléselemzés válasza nem feldolgozható. Próbáld újra később.")
    else:
        render_results(client, result, reference_date)
