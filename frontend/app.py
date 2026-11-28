"""A terheléstervező közös kerete, konfigurációja és navigációja."""

import os
from pathlib import Path

from dotenv import load_dotenv
import streamlit as st

from frontend.api_client import ApiClient
from frontend.views.subjects import render as render_subjects

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
st.set_page_config(page_title="Tanulási terheléstervező", page_icon="📚")

backend_url = os.getenv("BACKEND_URL")
if not backend_url:
    st.error("Hiányzik a backend beállítása. Futtasd a mise run setup parancsot.")
    st.stop()

client = ApiClient(backend_url, float(os.getenv("HTTP_TIMEOUT_SECONDS", "5")))


def show_subjects() -> None:
    """A Streamlit oldalfüggvényének nem lehet kötelező paramétere."""
    render_subjects(client)


subject_page = st.Page(show_subjects, title="Tantárgyak", icon="📚", default=True)
page = st.navigation([subject_page], position="hidden")
# Egy oldalnál a beépített menü rejtett, ezért külön linket jelenítünk meg.
st.sidebar.title("Tanulási terheléstervező")
st.sidebar.caption("ZH-k és beadandók")
st.sidebar.divider()
st.sidebar.caption("Menü")
st.sidebar.page_link(subject_page, label="Tantárgyak", icon="📚")
page.run()
