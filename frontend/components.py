"""Shared UI helpers and the cached MCP access layer.

Every data call goes Streamlit → SyncMCPClient → MCP server → TMDB service layer.
"""

from __future__ import annotations

import html
import json
from typing import Any
from urllib.parse import urlencode

import streamlit as st

from agent import MovieAgent
from config.settings import get_settings
from mcp_client import SyncMCPClient, ensure_http_server

PLACEHOLDER = "🎬"
PAGES: dict[str, Any] = {}  # filled by app.py with st.Page objects (for st.switch_page)


# ---------------------------------------------------------------- MCP access
@st.cache_resource(show_spinner="Connecting to MoviesVault MCP server…")
def get_mcp() -> SyncMCPClient:
    s = get_settings()
    if s.mcp_transport == "http" and s.mcp_autostart_server:
        ensure_http_server()
    client = SyncMCPClient()
    try:
        client.connect()
    except Exception:  # noqa: BLE001 - surfaced by callers / settings page
        pass
    return client


@st.cache_resource(show_spinner=False)
def get_agent() -> MovieAgent:
    return MovieAgent(get_mcp().manager)


@st.cache_data(ttl=600, show_spinner=False)
def _cached_call(name: str, args_json: str) -> dict[str, Any]:
    return get_mcp().call(name, json.loads(args_json))


def call_tool(name: str, **args: Any) -> dict[str, Any]:
    """Cached MCP tool call. Errors are not cached."""
    key = json.dumps(args, sort_keys=True, default=str)
    result = _cached_call(name, key)
    if not result.get("ok", False):
        _cached_call.clear()  # don't keep failures around
    return result


def show_error(result: dict[str, Any], what: str = "data") -> None:
    err = result.get("error") or {}
    kind = err.get("type", "Error")
    friendly = {
        "TMDBNotFound": "Nothing found.",
        "TMDBRateLimited": "TMDB is rate-limiting us; please retry shortly.",
        "TMDBAuthError": "TMDB rejected the credentials (check Settings).",
        "TMDBServerError": "TMDB is unreachable right now; please retry.",
        "ConnectionError": "MCP server is not reachable (see Settings).",
        "InvalidInput": err.get("message", "Invalid input."),
    }.get(kind, err.get("message", "Something went wrong."))
    st.warning(f"Couldn't load {what}: {friendly}")


# ---------------------------------------------------------------- rendering
def details_href(item: dict[str, Any]) -> str:
    mt = item.get("media_type", "movie")
    if mt == "person":
        return "people?" + urlencode({"id": item["id"]})
    return "movie_details?" + urlencode({"id": item["id"], "type": mt})


def _img(url: str | None, alt: str) -> str:
    if url:
        return f'<img src="{html.escape(url)}" alt="{html.escape(alt)}" loading="lazy"/>'
    return f'<div class="mv-ph">{PLACEHOLDER}</div>'


def poster_grid(items: list[dict[str, Any]], *, empty: str = "No results.") -> None:
    if not items:
        st.caption(empty)
        return
    cards = []
    for it in items:
        title = it.get("title") or it.get("name") or "Untitled"
        is_person = it.get("media_type") == "person" or "known_for_department" in it
        img_url = it.get("profile_url") if is_person else it.get("poster_url")
        if is_person:
            sub = f'<span>{html.escape(it.get("known_for_department") or "")}</span>'
        else:
            rating = it.get("rating")
            year = it.get("year") or ""
            sub = (f"<span>{year}</span>"
                   f'<span class="mv-rating">{"★ " + format(rating, ".1f") if rating else "—"}</span>')
        href = details_href({**it, "media_type": "person" if is_person else it.get("media_type", "movie")})
        cards.append(
            f'<a class="mv-card" href="{href}" target="_self">{_img(img_url, title)}'
            f'<div class="mv-meta"><div class="mv-title">{html.escape(title)}</div>'
            f'<div class="mv-sub">{sub}</div></div></a>'
        )
    st.markdown(f'<div class="mv-grid">{"".join(cards)}</div>', unsafe_allow_html=True)


def section(title: str) -> None:
    st.markdown(f'<div class="mv-section">{html.escape(title)}</div>', unsafe_allow_html=True)


def pills(values: list[str]) -> str:
    return "".join(f'<span class="mv-pill">{html.escape(v)}</span>' for v in values)


def stat(label: str, value: Any) -> str:
    v = "—" if value in (None, "", 0) else value
    return f'<div class="mv-stat"><div class="k">{html.escape(label)}</div><div class="v">{html.escape(str(v))}</div></div>'


def hero(title: str, subtitle: str) -> None:
    st.markdown(f'<div class="mv-hero"><h1>{title}</h1><p>{html.escape(subtitle)}</p></div>',
                unsafe_allow_html=True)


def footer() -> None:
    st.markdown(
        '<div class="mv-footer">Data from TMDB via the MoviesVault MCP server. '
        "This product uses the TMDB API but is not endorsed or certified by TMDB.</div>",
        unsafe_allow_html=True,
    )


def fmt_runtime(minutes: int | None) -> str | None:
    if not minutes:
        return None
    return f"{minutes // 60}h {minutes % 60}m" if minutes >= 60 else f"{minutes}m"


def fmt_money(v: int | None) -> str | None:
    return f"${v:,.0f}" if v else None
