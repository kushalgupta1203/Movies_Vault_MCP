"""LangGraph wiring + a high-level MovieAgent facade (async and sync)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from agent.llm import get_chat_models
from agent.nodes import AgentNodes
from agent.state import AgentState, ToolCallInfo
from agent.tools import load_tools
from config.logging import get_logger, redact
from config.settings import get_settings
from mcp_client import MCPClientManager, get_runner

log = get_logger(__name__)


def build_graph(
    llm: BaseChatModel | Sequence[BaseChatModel],
    tools: list[BaseTool],
    max_iterations: int | None = None,
    checkpointer: Any | None = None,
) -> CompiledStateGraph:
    nodes = AgentNodes(llm, tools, max_iterations or get_settings().max_agent_iterations)
    g = StateGraph(AgentState)
    g.add_node("process_input", nodes.process_input)
    g.add_node("identify_intent", nodes.identify_intent)
    g.add_node("plan_query", nodes.plan_query)
    g.add_node("select_tools", nodes.select_tools)
    g.add_node("execute_tools", nodes.execute_tools)
    g.add_node("process_results", nodes.process_results)
    g.add_node("generate_response", nodes.generate_response)

    g.add_edge(START, "process_input")
    g.add_conditional_edges("process_input", nodes.route_after_input)
    g.add_edge("identify_intent", "plan_query")
    g.add_edge("plan_query", "select_tools")
    g.add_conditional_edges("select_tools", nodes.route_after_select)
    g.add_edge("execute_tools", "process_results")
    g.add_edge("process_results", "select_tools")  # loop until no more tool calls
    g.add_edge("generate_response", END)
    return g.compile(checkpointer=checkpointer if checkpointer is not None else MemorySaver())


def friendly_error(exc: BaseException) -> str:
    text = str(exc)
    if "503" in text or "UNAVAILABLE" in text or "overloaded" in text.lower():
        return "The AI model is busy right now (high demand). Please try again in a moment."
    if "504" in text or "DEADLINE" in text or isinstance(exc, TimeoutError):
        return "The AI model took too long to respond. Please try again."
    if "429" in text or "RESOURCE_EXHAUSTED" in text:
        return "The AI model's rate limit was reached. Please wait a minute and retry."
    if isinstance(exc, ConnectionError) or "MCP" in text:
        return "I couldn't reach the MoviesVault MCP server. Check the Settings page."
    return f"Sorry, something went wrong while answering ({type(exc).__name__})."


@dataclass
class AgentResult:
    response: str
    tool_calls: list[ToolCallInfo] = field(default_factory=list)
    intent: str = "general"
    iterations: int = 0
    errors: list[str] = field(default_factory=list)


class MovieAgent:
    """Owns the MCP connection, the compiled graph and its MemorySaver."""

    def __init__(self, manager: MCPClientManager | None = None,
                 llm: BaseChatModel | Sequence[BaseChatModel] | None = None) -> None:
        self.manager = manager or MCPClientManager()
        self._llm = llm
        self._graph: CompiledStateGraph | None = None

    async def _ensure_graph(self) -> CompiledStateGraph:
        if self._graph is None:
            tools = await load_tools(self.manager)
            self._graph = build_graph(self._llm or get_chat_models(), tools)
        return self._graph

    async def ainvoke(self, query: str, thread_id: str | None = None) -> AgentResult:
        thread_id = thread_id or str(uuid.uuid4())
        try:
            graph = await self._ensure_graph()
            state = await graph.ainvoke(
                {"messages": [HumanMessage(query)]},
                config={"configurable": {"thread_id": thread_id}, "recursion_limit": 60},
            )
        except Exception as exc:  # noqa: BLE001 - surface a friendly, sanitized error
            detail = redact(str(exc))[:300]
            log.error("agent failed: %s: %s", type(exc).__name__, detail)
            return AgentResult(response=friendly_error(exc), errors=[detail])
        return AgentResult(
            response=state.get("final_response", ""),
            tool_calls=state.get("tool_calls", []) or [],
            intent=state.get("intent", "general"),
            iterations=state.get("iteration_count", 0),
            errors=state.get("errors", []) or [],
        )

    def invoke(self, query: str, thread_id: str | None = None) -> AgentResult:
        """Sync bridge (runs on the shared background loop)."""
        return get_runner().run(self.ainvoke(query, thread_id), timeout=300)
