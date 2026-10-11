"""A terheléstervező kezdőfelülete és a kapcsolat ellenőrzése."""

import os
from pathlib import Path

from dotenv import load_dotenv
import httpx
import streamlit as st

from api_client import ApiClient

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
st.set_page_config(page_title="Tanulási terheléstervező", page_icon="📚")
st.title("ZH- és beadandóterhelés-tervező")
st.write("Itt követheted majd a határidőidet és a tanulási terhelésedet.")
st.info("A tantárgyak és feladatok kezelése a következő fejlesztési lépésben készül el.")

backend_url = os.getenv("BACKEND_URL")
if not backend_url:
    st.error("Hiányzik a backend beállítása. Futtasd a mise run setup parancsot.")
    st.stop()

client = ApiClient(backend_url, float(os.getenv("HTTP_TIMEOUT_SECONDS", "5")))
st.button("Kapcsolat újraellenőrzése")
for label, is_database in [("Backend", False), ("Adatbázis", True)]:
    try:
        result = client.health(database=is_database)
        if result.get("status") == "ok":
            st.success(f"{label}: elérhető")
        else:
            st.warning(f"{label}: váratlan állapotválasz")
    except httpx.HTTPError:
        st.error(f"{label}: nem elérhető. Ellenőrizd, hogy a szolgáltatás fut-e.")
