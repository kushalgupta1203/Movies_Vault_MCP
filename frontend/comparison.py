"""Two-movie side-by-side comparison."""

from __future__ import annotations

from typing import Any

import streamlit as st

from frontend.components import call_tool, fmt_runtime, footer, hero, pills, show_error


def _picker(col: Any, key: str, default: str) -> int | None:
    with col:
        q = st.text_input(f"Movie {key}", value=default, key=f"cmp_q_{key}")
        if not q:
            return None
        res = call_tool("search_movies", query=q, limit=8)
        if not res.get("ok"):
            show_error(res, "search")
            return None
        items = res.get("results", [])
        if not items:
            st.info("No matches.")
            return None
        labels = {f"{i['title']} ({i.get('year') or '—'})": i["id"] for i in items}
        return labels[st.selectbox("Pick", list(labels), key=f"cmp_s_{key}")]


def _winner(a: float | None, b: float | None) -> tuple[str, str]:
    if a is None or b is None or a == b:
        return "", ""
    return ("🏆", "") if a > b else ("", "🏆")


def render() -> None:
    hero("Com<span class=\"accent\">pare</span>", "Two movies, side by side.")
    c1, c2 = st.columns(2)
    a_id = _picker(c1, "A", "Inception")
    b_id = _picker(c2, "B", "Interstellar")
    if not a_id or not b_id:
        return
    a = call_tool("get_movie_details", movie_id=a_id)
    b = call_tool("get_movie_details", movie_id=b_id)
    for d in (a, b):
        if not d.get("ok"):
            show_error(d, "details")
            return

    cols = st.columns(2)
    for col, d in zip(cols, (a, b), strict=True):
        with col:
            if d.get("poster_url"):
                st.image(d["poster_url"], width=220)
            st.markdown(f"### {d['title']} ({d.get('year') or '—'})")
            st.markdown(pills(d.get("genres", [])), unsafe_allow_html=True)

    rows = [
        ("Rating", "rating", lambda v: f"★ {v:.1f}"),
        ("Votes", "vote_count", lambda v: f"{v:,}"),
        ("Popularity", "popularity", lambda v: f"{v:.1f}"),
        ("Runtime", "runtime", fmt_runtime),
        ("Year", "year", str),
    ]
    table = ["| Metric | " + a["title"] + " | " + b["title"] + " |", "|---|---|---|"]
    for label, key, fmt in rows:
        va, vb = a.get(key), b.get(key)
        wa, wb = _winner(va, vb) if key not in ("year", "runtime") else ("", "")
        table.append(f"| {label} | {fmt(va) if va else '—'} {wa} | {fmt(vb) if vb else '—'} {wb} |")
    table.append(f"| Genres | {', '.join(a.get('genres', []))} | {', '.join(b.get('genres', []))} |")
    table.append(f"| Director | {', '.join(a.get('directors', []))} | {', '.join(b.get('directors', []))} |")
    st.markdown("\n".join(table))

    shared = sorted(set(a.get("genres", [])) & set(b.get("genres", [])))
    if shared:
        st.caption("Shared genres: " + ", ".join(shared))
    o1, o2 = st.columns(2)
    o1.markdown(f"**Overview — {a['title']}**\n\n{a.get('overview', '')}")
    o2.markdown(f"**Overview — {b['title']}**\n\n{b.get('overview', '')}")
    footer()
