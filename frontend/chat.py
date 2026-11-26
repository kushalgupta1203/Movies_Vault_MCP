"""AI chat page (LangGraph agent → MCP tools)."""

from __future__ import annotations

import json
import uuid
from typing import Any

import streamlit as st

from frontend.components import get_agent, hero

EXAMPLES = [
    "Top 10 sci-fi movies after 2015",
    "Five highly rated Christopher Nolan movies",
    "Movies where Leonardo DiCaprio and Tom Hardy both appear",
    "Movies similar to Interstellar",
    "Highly rated thrillers from the last five years",
    "Trending TV shows this week",
    "Cast, genres and trailer for Dune: Part Two",
    "Compare Inception and Interstellar",
]


def _tools_expander(calls: list[dict[str, Any]]) -> None:
    if not calls:
        return
    with st.expander(f"🛠️ MCP tools used ({len(calls)})"):
        for c in calls:
            icon = "✅" if c["status"] == "success" else "⚠️"
            retry = " · retried" if c.get("retried") else ""
            st.markdown(
                f'{icon} <span class="mv-tool"><b>{c["name"]}</b>'
                f'({json.dumps(c["args"], ensure_ascii=False)}){retry}</span>',
                unsafe_allow_html=True,
            )
            if c.get("error"):
                st.caption(c["error"])


def render() -> None:
    hero("AI <span class=\"accent\">Chat</span>",
         "Ask in plain English. The agent plans, calls MCP tools, and summarises.")
    ss = st.session_state
    ss.setdefault("chat_history", [])
    ss.setdefault("thread_id", str(uuid.uuid4()))

    with st.sidebar:
        st.markdown("**Try:**")
        for ex in EXAMPLES:
            if st.button(ex, key=f"ex_{ex}", width="stretch"):
                ss["pending_prompt"] = ex
        if st.button("🧹 New conversation", width="stretch"):
            ss["chat_history"] = []
            ss["thread_id"] = str(uuid.uuid4())
            st.rerun()

    for msg in ss["chat_history"]:
        with st.chat_message(msg["role"], avatar="🎬" if msg["role"] == "assistant" else None):
            st.markdown(msg["content"])
            _tools_expander(msg.get("tool_calls", []))

    prompt = st.chat_input("Ask about movies, TV shows or people…")
    prompt = prompt or ss.pop("pending_prompt", None)
    if not prompt:
        return

    ss["chat_history"].append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant", avatar="🎬"):
        with st.status("Thinking and calling MCP tools…", expanded=False) as status:
            result = get_agent().invoke(prompt, ss["thread_id"])
            for c in result.tool_calls:
                status.write(f"{'✅' if c['status'] == 'success' else '⚠️'} `{c['name']}`")
            label = (f"Done · {len(result.tool_calls)} tool call(s) · intent: {result.intent}"
                     if result.response else "Failed")
            status.update(label=label, state="complete" if not result.errors or result.tool_calls else "error")
        st.markdown(result.response)
        calls = [dict(c) for c in result.tool_calls]
        _tools_expander(calls)
    ss["chat_history"].append({"role": "assistant", "content": result.response, "tool_calls": calls})
