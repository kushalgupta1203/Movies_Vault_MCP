"""Discovery page: search + filters + sort + pagination (all via MCP tools)."""

from __future__ import annotations

from datetime import date

import streamlit as st

from frontend.components import call_tool, footer, hero, poster_grid, show_error

SORTS = {
    "movie": {"Most popular": "popularity.desc", "Highest rated": "vote_average.desc",
              "Most voted": "vote_count.desc", "Newest": "primary_release_date.desc",
              "Top grossing": "revenue.desc"},
    "tv": {"Most popular": "popularity.desc", "Highest rated": "vote_average.desc",
           "Most voted": "vote_count.desc", "Newest": "first_air_date.desc"},
}


def _genres(kind: str) -> list[str]:
    res = call_tool("get_movie_genres" if kind == "movie" else "get_tv_genres")
    return [g["name"] for g in res.get("genres", [])] if res.get("ok") else []


def render() -> None:
    hero("Disc<span class=\"accent\">over</span>", "Search or filter by genre, year, rating and more.")
    ss = st.session_state
    ss.setdefault("discover_page", 1)

    kind_label = st.radio("Type", ["Movies", "TV shows"], horizontal=True, label_visibility="collapsed")
    kind = "movie" if kind_label == "Movies" else "tv"
    query = st.text_input("Search by title", placeholder="Leave empty to use filters")

    all_genres = _genres(kind)
    preset = [g for g in ss.pop("discover_genres", []) if g in all_genres]
    with st.expander("Filters", expanded=not query):
        c1, c2 = st.columns(2)
        genres = c1.multiselect("Genres (all must match)", all_genres, default=preset)
        sort_label = c2.selectbox("Sort by", list(SORTS[kind]))
        c3, c4, c5 = st.columns(3)
        this_year = date.today().year
        years = c3.slider("Year range", 1920, this_year + 1, (1990, this_year + 1))
        min_rating = c4.slider("Min rating", 0.0, 10.0, 6.0, 0.5)
        min_votes = c5.number_input("Min votes", 0, 50000, 200, step=50)
        lang = st.text_input("Original language (ISO 639-1, optional)", max_chars=2,
                             placeholder="e.g. en, ko, hi, ja")

    filters_sig = (kind, query, tuple(genres), sort_label, years, min_rating, min_votes, lang)
    if ss.get("discover_sig") != filters_sig:
        ss["discover_sig"] = filters_sig
        ss["discover_page"] = 1
    page = ss["discover_page"]

    if query.strip():
        tool = "search_movies" if kind == "movie" else "search_tv_shows"
        res = call_tool(tool, query=query.strip(), page=page, limit=20)
    else:
        filters = {
            "genres": genres or None, "year_from": years[0], "year_to": years[1],
            "min_rating": min_rating or None, "min_votes": int(min_votes) or None,
            "sort_by": SORTS[kind][sort_label], "original_language": lang.strip().lower() or None,
            "page": page,
        }
        filters = {k: v for k, v in filters.items() if v is not None}
        res = call_tool("discover_movies" if kind == "movie" else "discover_tv_shows",
                        filters=filters, limit=20)

    if not res.get("ok"):
        show_error(res, "results")
        return
    total_pages = max(1, int(res.get("total_pages", 1)))
    st.caption(f"{res.get('total_results', 0):,} results · page {page} of {total_pages}")
    poster_grid(res.get("results", []))

    p1, p2, p3 = st.columns([1, 2, 1])
    if p1.button("← Previous", disabled=page <= 1, width="stretch"):
        ss["discover_page"] = page - 1
        st.rerun()
    p2.markdown(f"<div style='text-align:center;padding-top:8px'>Page {page} / {total_pages}</div>",
                unsafe_allow_html=True)
    if p3.button("Next →", disabled=page >= total_pages, width="stretch"):
        ss["discover_page"] = page + 1
        st.rerun()
    footer()
