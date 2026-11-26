"""MoviesVault Streamlit entrypoint: `streamlit run app.py`."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from config.logging import setup_logging  # noqa: E402
from frontend import chat, comparison, discovery, home, movie_details, people, settings  # noqa: E402
from frontend.components import PAGES, get_mcp  # noqa: E402
from frontend.styles import inject_css  # noqa: E402

st.set_page_config(page_title="MoviesVault", page_icon="🎬", layout="wide")
setup_logging()
inject_css()

PAGES.update({
    "home": st.Page(home.render, title="Home", icon="🏠", url_path="home", default=True),
    "chat": st.Page(chat.render, title="AI Chat", icon="✨", url_path="chat"),
    "discovery": st.Page(discovery.render, title="Discover", icon="🔎", url_path="discover"),
    "details": st.Page(movie_details.render, title="Movie Details", icon="🎞️", url_path="movie_details"),
    "people": st.Page(people.render, title="People", icon="👤", url_path="people"),
    "comparison": st.Page(comparison.render, title="Compare", icon="⚖️", url_path="compare"),
    "settings": st.Page(settings.render, title="Settings", icon="⚙️", url_path="settings"),
})

with st.sidebar:
    st.markdown("## 🎬 Movies<span style='color:#E5B13A'>Vault</span>", unsafe_allow_html=True)
    st.caption("Streamlit → LangGraph / MCP client → MCP server → TMDB")

nav = st.navigation(list(PAGES.values()))
get_mcp()  # warm the shared MCP session (auto-starts the server if configured)
nav.run()
