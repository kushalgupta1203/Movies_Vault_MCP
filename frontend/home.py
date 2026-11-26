"""Home page."""

from __future__ import annotations

import streamlit as st

from frontend.components import PAGES, call_tool, footer, hero, poster_grid, section, show_error

CATEGORIES = ["Action", "Science Fiction", "Thriller", "Comedy", "Drama", "Horror",
              "Animation", "Romance", "Crime", "Documentary"]


def _row(title: str, tool: str, **args: object) -> None:
    section(title)
    res = call_tool(tool, limit=12, **args)
    if res.get("ok"):
        poster_grid(res.get("results", []))
    else:
        show_error(res, title.lower())


def render() -> None:
    hero('Movies<span class="accent">Vault</span>',
         "Agentic movie & TV discovery — every result flows through a live MCP server.")

    c1, c2 = st.columns([3, 1])
    with c1:
        q = st.text_input("Ask anything", placeholder="e.g. Movies where DiCaprio and Tom Hardy both appear",
                          label_visibility="collapsed")
    with c2:
        if st.button("Ask the AI ✨", width="stretch") and q:
            st.session_state["pending_prompt"] = q
            st.switch_page(PAGES["chat"])

    section("Browse by genre")
    cols = st.columns(5)
    for i, g in enumerate(CATEGORIES):
        if cols[i % 5].button(g, key=f"cat_{g}", width="stretch"):
            st.session_state["discover_genres"] = [g]
            st.switch_page(PAGES["discovery"])

    _row("🔥 Trending movies this week", "get_trending_movies", time_window="week")
    _row("🍿 Popular now", "get_popular_movies")
    _row("🏆 Top rated", "get_top_rated_movies")
    _row("📺 Trending TV", "get_trending_tv_shows", time_window="week")
    footer()
