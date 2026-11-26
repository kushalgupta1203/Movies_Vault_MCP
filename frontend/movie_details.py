"""Movie / TV details page."""

from __future__ import annotations

import html

import streamlit as st

from frontend.components import (
    call_tool, fmt_money, fmt_runtime, footer, pills, poster_grid, section, show_error, stat,
)


def _pick_title() -> tuple[int, str] | None:
    st.markdown("### 🎞️ Movie / TV details")
    kind = st.radio("Type", ["Movie", "TV show"], horizontal=True, label_visibility="collapsed")
    q = st.text_input("Find a title", placeholder="e.g. Interstellar")
    if not q:
        st.caption("Search a title, or open any poster card from Home / Discover.")
        return None
    mt = "movie" if kind == "Movie" else "tv"
    res = call_tool("search_movies" if mt == "movie" else "search_tv_shows", query=q, limit=10)
    if not res.get("ok"):
        show_error(res, "search results")
        return None
    items = res.get("results", [])
    if not items:
        st.info("No matches.")
        return None
    labels = {f"{i['title']} ({i.get('year') or '—'})": i["id"] for i in items}
    choice = st.selectbox("Select", list(labels))
    return labels[choice], mt


def render() -> None:
    qp = st.query_params
    if "id" in qp and qp["id"].isdigit():
        media_id, mt = int(qp["id"]), qp.get("type", "movie")
        if st.button("← Search another title"):
            st.query_params.clear()
            st.rerun()
    else:
        picked = _pick_title()
        if not picked:
            return
        media_id, mt = picked

    is_movie = mt != "tv"
    d = call_tool("get_movie_details" if is_movie else "get_tv_details",
                  **({"movie_id": media_id} if is_movie else {"tv_id": media_id}))
    if not d.get("ok"):
        show_error(d, "details")
        return

    if d.get("backdrop_url"):
        st.markdown(f'<img class="mv-backdrop" src="{html.escape(d["backdrop_url"].replace("w780", "w1280"))}"/>',
                    unsafe_allow_html=True)
    c1, c2 = st.columns([1, 2.4])
    with c1:
        if d.get("poster_url"):
            st.image(d["poster_url"].replace("w342", "w500"), width="stretch")
        else:
            st.markdown('<div class="mv-card"><div class="mv-ph">🎬</div></div>', unsafe_allow_html=True)
    with c2:
        st.markdown(f"## {html.escape(d['title'])} <span style='color:#888'>({d.get('year') or '—'})</span>",
                    unsafe_allow_html=True)
        if d.get("tagline"):
            st.markdown(f"*{d['tagline']}*")
        st.markdown(pills(d.get("genres", [])), unsafe_allow_html=True)
        st.write(d.get("overview") or "No overview available.")
        s = st.columns(4)
        s[0].markdown(stat("Rating", f"★ {d['rating']:.1f}" if d.get("rating") else None), unsafe_allow_html=True)
        s[1].markdown(stat("Votes", f"{d.get('vote_count', 0):,}"), unsafe_allow_html=True)
        s[2].markdown(stat("Popularity", d.get("popularity")), unsafe_allow_html=True)
        s[3].markdown(stat("Runtime", fmt_runtime(d.get("runtime"))), unsafe_allow_html=True)
        meta = [f"**Release:** {d.get('release_date') or '—'}", f"**Status:** {d.get('status') or '—'}"]
        if d.get("directors"):
            meta.append(f"**{'Director' if is_movie else 'Created by'}:** {', '.join(d['directors'])}")
        if is_movie and (d.get("budget") or d.get("revenue")):
            meta.append(f"**Budget:** {fmt_money(d.get('budget')) or '—'} · "
                        f"**Revenue:** {fmt_money(d.get('revenue')) or '—'}")
        if not is_movie:
            meta.append(f"**Seasons:** {d.get('number_of_seasons')} · **Episodes:** {d.get('number_of_episodes')}")
        st.markdown("  \n".join(meta))
        if d.get("trailer_url"):
            st.link_button("▶ Watch trailer", d["trailer_url"])

    credits = call_tool("get_movie_credits" if is_movie else "get_tv_credits",
                        **({"movie_id": media_id} if is_movie else {"tv_id": media_id}), cast_limit=12)
    if credits.get("ok"):
        section("Cast")
        poster_grid([{**c, "media_type": "person", "known_for_department": c.get("character") or ""}
                     for c in credits.get("cast", [])])
        crew = credits.get("crew", [])
        if crew:
            section("Key crew")
            st.markdown(" · ".join(f"**{c['name']}** ({c.get('job')})" for c in crew[:12]))

    if is_movie:
        vids = call_tool("get_movie_videos", movie_id=media_id)
        links = [v for v in vids.get("videos", []) if v.get("url")][:6] if vids.get("ok") else []
        if links:
            section("Trailers & videos")
            st.markdown("\n".join(f"- [{v['name']}]({v['url']}) · {v['type']}" for v in links))

        tabs = st.tabs(["Recommendations", "Similar", "Reviews", "Where to watch"])
        with tabs[0]:
            r = call_tool("get_movie_recommendations", movie_id=media_id, limit=12)
            poster_grid(r.get("results", [])) if r.get("ok") else show_error(r, "recommendations")
        with tabs[1]:
            r = call_tool("get_similar_movies", movie_id=media_id, limit=12)
            poster_grid(r.get("results", [])) if r.get("ok") else show_error(r, "similar movies")
        with tabs[2]:
            r = call_tool("get_movie_reviews", movie_id=media_id, limit=5)
            if r.get("ok") and r.get("results"):
                for rv in r["results"]:
                    with st.container(border=True):
                        st.markdown(f"**{rv['author']}** {('· ★ ' + str(rv['rating'])) if rv.get('rating') else ''}")
                        st.write(rv.get("content", ""))
            else:
                st.caption("No reviews yet.")
        with tabs[3]:
            r = call_tool("get_movie_watch_providers", movie_id=media_id, region="US")
            regions = r.get("regions", {}) if r.get("ok") else {}
            if regions.get("US"):
                info = regions["US"]
                for kind in ("flatrate", "rent", "buy"):
                    if info.get(kind):
                        st.markdown(f"**{kind.title()}:** {', '.join(info[kind])}")
                st.caption("Watch provider data by JustWatch.")
            else:
                st.caption("No US provider data.")
    else:
        r = call_tool("get_tv_recommendations", tv_id=media_id, limit=12)
        if r.get("ok"):
            section("Recommendations")
            poster_grid(r.get("results", []))
    footer()
