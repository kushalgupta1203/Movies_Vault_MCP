"""Settings / status page (booleans only — never secret values)."""

from __future__ import annotations

import streamlit as st

from agent.llm import available_providers
from config.settings import get_settings
from frontend.components import _cached_call, get_mcp, hero
from mcp_client import server_is_up


def render() -> None:
    hero("Set<span class=\"accent\">tings</span>", "Connection and configuration status.")
    s = get_settings()
    mcp = get_mcp()

    st.subheader("MCP server")
    up = server_is_up() if s.mcp_transport == "http" else mcp.connected
    st.write(f"Transport: **{s.mcp_transport}**" + (f" · URL: `{s.mcp_url}`" if s.mcp_transport == "http" else ""))
    st.write(("🟢 Reachable" if up else "🔴 Not reachable") + (" · session connected" if mcp.connected else ""))
    st.write(f"Auto-start server: **{s.mcp_autostart_server}**")
    if mcp.connected or up:
        try:
            names = mcp.tool_names()
            with st.expander(f"Discovered tools ({len(names)})"):
                st.write(", ".join(sorted(names)))
            with st.expander("Resources & prompts"):
                st.write(mcp.list_resources())
                st.write(mcp.list_prompts())
        except Exception as exc:  # noqa: BLE001
            st.warning(f"Could not list tools: {type(exc).__name__}")

    st.subheader("TMDB connectivity (via MCP)")
    if st.button("Test TMDB"):
        r = mcp.call("get_movie_genres", {})
        if r.get("ok"):
            st.success(f"TMDB OK · {len(r.get('genres', []))} movie genres")
        else:
            st.error(f"TMDB check failed: {r.get('error', {}).get('type')}")

    st.subheader("LLM")
    st.write(f"Provider: **{s.llm_provider}** (available: {', '.join(available_providers())})")
    st.write(f"Model: **{s.llm_model}** · fallbacks: {s.llm_fallback_models or '—'}")
    st.write(f"Max agent iterations: **{s.max_agent_iterations}**")

    st.subheader("Configuration")
    for name, present in s.config_status().items():
        st.write(f"{'✅' if present else '❌'} `{name}` {'configured' if present else 'missing'}")

    if st.button("Clear UI cache"):
        _cached_call.clear()
        st.success("Cache cleared.")
