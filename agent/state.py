"""Typed LangGraph state (independent of Streamlit session state)."""

from __future__ import annotations

from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class ToolCallInfo(TypedDict):
    id: str
    name: str
    args: dict[str, Any]
    status: str  # "success" | "error"
    error: str | None
    retried: bool


def accumulate(old: list[Any] | None, new: list[Any] | None) -> list[Any]:
    """Append per-turn items; passing None resets the list (start of a new turn)."""
    if new is None:
        return []
    return [*(old or []), *new]


class AgentState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    intent: str
    plan: str
    tool_calls: Annotated[list[ToolCallInfo], accumulate]
    tool_results: Annotated[list[dict[str, Any]], accumulate]
    errors: Annotated[list[str], accumulate]
    iteration_count: int
    final_response: str
