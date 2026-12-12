"""A terheléstervező közös kerete, konfigurációja és navigációja."""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
import streamlit as st

# A Streamlit Cloudban a projekt gyökere hiányozhat a Python keresési útvonalából.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from frontend.api_client import ApiClient
from frontend.views.planning import render as render_planning
from frontend.views.subjects import render as render_subjects
from frontend.views.tasks import render as render_tasks

load_dotenv(PROJECT_ROOT / ".env")
st.set_page_config(page_title="Tanulási terheléstervező", page_icon="📚")

backend_url = os.getenv("BACKEND_URL")
if not backend_url:
    st.error("Hiányzik a backend beállítása. Futtasd a mise run setup parancsot.")
    st.stop()

client = ApiClient(backend_url, float(os.getenv("HTTP_TIMEOUT_SECONDS", "5")))


def show_subjects() -> None:
    """A Streamlit oldalfüggvényének nem lehet kötelező paramétere."""
    render_subjects(client)


def show_tasks() -> None:
    """Jelenítsd meg a feladatokat a közös API-klienssel."""
    render_tasks(client)


def show_planning() -> None:
    """Jelenítsd meg a terheléstervezést a közös API-klienssel."""
    render_planning(client)


subject_page = st.Page(show_subjects, title="Tantárgyak", icon="📚", default=True)
task_page = st.Page(show_tasks, title="Feladatok", icon="📝", url_path="feladatok")
planning_page = st.Page(
    show_planning, title="Terheléstervezés", icon="📊", url_path="terheles"
)
page = st.navigation([subject_page, task_page, planning_page], position="hidden")
# A menüt saját linkekkel jelenítjük meg az alkalmazás neve alatt.
st.sidebar.title("Tanulási terheléstervező")
st.sidebar.caption("ZH-k és beadandók")
st.sidebar.divider()
st.sidebar.caption("Menü")
st.sidebar.page_link(subject_page, label="Tantárgyak", icon="📚")
st.sidebar.page_link(task_page, label="Feladatok", icon="📝")
st.sidebar.page_link(planning_page, label="Terheléstervezés", icon="📊")
page.run()
