"""People page."""

from __future__ import annotations

import streamlit as st

from frontend.components import call_tool, footer, hero, poster_grid, section, show_error

GENDER = {1: "Female", 2: "Male", 3: "Non-binary"}


def _pick_person() -> int | None:
    q = st.text_input("Search a person", placeholder="e.g. Christopher Nolan")
    if not q:
        section("Trending people")
        r = call_tool("get_trending_people", limit=12)
        poster_grid(r.get("results", [])) if r.get("ok") else show_error(r, "trending people")
        return None
    res = call_tool("search_people", query=q, limit=10)
    if not res.get("ok"):
        show_error(res, "people")
        return None
    people = res.get("results", [])
    if not people:
        st.info("No matches.")
        return None
    labels = {f"{p['name']} · {p.get('known_for_department') or ''}": p["id"] for p in people}
    return labels[st.selectbox("Select", list(labels))]


def render() -> None:
    hero("Peo<span class=\"accent\">ple</span>", "Actors, directors and crew — biography and credits.")
    qp = st.query_params
    if "id" in qp and qp["id"].isdigit():
        pid: int | None = int(qp["id"])
        if st.button("← Search someone else"):
            st.query_params.clear()
            st.rerun()
    else:
        pid = _pick_person()
    if not pid:
        footer()
        return

    p = call_tool("get_person_details", person_id=pid)
    if not p.get("ok"):
        show_error(p, "person")
        return
    c1, c2 = st.columns([1, 3])
    with c1:
        if p.get("profile_url"):
            st.image(p["profile_url"], width="stretch")
        else:
            st.markdown('<div class="mv-card"><div class="mv-ph">👤</div></div>', unsafe_allow_html=True)
    with c2:
        st.markdown(f"## {p['name']}")
        facts = [f"**Known for:** {p.get('known_for_department') or '—'}",
                 f"**Born:** {p.get('birthday') or '—'}" + (f" in {p['place_of_birth']}" if p.get("place_of_birth") else "")]
        if p.get("deathday"):
            facts.append(f"**Died:** {p['deathday']}")
        if p.get("gender") in GENDER:
            facts.append(f"**Gender:** {GENDER[p['gender']]}")
        st.markdown("  \n".join(facts))
        st.write(p.get("biography") or "No biography available.")

    sort = st.radio("Sort credits by", ["popularity", "rating", "year"], horizontal=True)
    t1, t2 = st.tabs(["🎬 Movies", "📺 TV"])
    with t1:
        r = call_tool("get_person_movie_credits", person_id=pid, role="all", sort_by=sort, limit=24)
        if r.get("ok"):
            for part, label in (("cast", "Acting"), ("crew", "Crew")):
                if r.get(part):
                    section(f"{label} ({r.get('total_' + part, len(r[part]))})")
                    poster_grid([{**c, "media_type": "movie"} for c in r[part]])
        else:
            show_error(r, "movie credits")
    with t2:
        r = call_tool("get_person_tv_credits", person_id=pid, role="all", sort_by=sort, limit=24)
        if r.get("ok"):
            for part, label in (("cast", "Acting"), ("crew", "Crew")):
                if r.get(part):
                    section(f"{label} ({r.get('total_' + part, len(r[part]))})")
                    poster_grid([{**c, "media_type": "tv"} for c in r[part]])
            if not r.get("cast") and not r.get("crew"):
                st.caption("No TV credits.")
        else:
            show_error(r, "TV credits")
    footer()
