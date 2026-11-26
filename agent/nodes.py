"""Graph nodes: process_input → identify_intent → plan_query → select_tools ⇄ execute_tools
→ process_results → … → generate_response."""

from __future__ import annotations

import json
import re
from typing import Any, Literal, Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import BaseTool
from langgraph.prebuilt import ToolNode

from agent.llm import with_tools_and_fallbacks
from agent.prompts import LIMIT_NOTE, PLAN_HINTS, system_prompt
from agent.state import AgentState, ToolCallInfo
from config.logging import get_logger, redact

log = get_logger(__name__)

TRANSIENT_ERRORS = {"TMDBServerError", "TMDBRateLimited", "ConnectionError", "InternalError"}
MAX_HISTORY_MESSAGES = 40

_INTENT_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("comparison", re.compile(r"\b(compare|comparison|vs\.?|versus|better than)\b", re.I)),
    ("people_intersection", re.compile(
        r"\b(both|together|and)\b.*\b(appear|star|act|movies? with|films? with|co-?star)|"
        r"\b(movies?|films?)\b.*\bwhere\b.*\band\b.*\b(both|appear)", re.I)),
    ("similar", re.compile(r"\b(similar|like|resembl)", re.I)),
    ("filmography", re.compile(r"(filmography|'s (movies|films)|directed by|movies by|films by|"
                               r"career|acted in|starring)", re.I)),
    ("trending", re.compile(r"\btrending\b", re.I)),
    ("details", re.compile(r"\b(cast|crew|trailer|runtime|budget|reviews?|details?|plot|"
                           r"where (can i|to) (watch|stream))\b", re.I)),
    ("recommendation", re.compile(r"\b(recommend|suggest|prefer|i like|i love)\b", re.I)),
    ("discover", re.compile(r"\b(top|best|highly rated|highest|after|before|since|last \d+|"
                            r"genre|sci-?fi|thriller|horror|comedy|drama|action|romance)\b", re.I)),
    ("tv", re.compile(r"\b(tv|series|show|season|episode)s?\b", re.I)),
]


def classify_intent(text: str) -> str:
    for intent, pattern in _INTENT_RULES:
        if pattern.search(text):
            return intent
    return "general"


def _last_human(messages: list[AnyMessage]) -> HumanMessage | None:
    for m in reversed(messages):
        if isinstance(m, HumanMessage):
            return m
    return None


def _current_turn(messages: list[AnyMessage]) -> list[AnyMessage]:
    for i in range(len(messages) - 1, -1, -1):
        if isinstance(messages[i], HumanMessage):
            return messages[i:]
    return messages


def _trim_history(messages: list[AnyMessage]) -> list[AnyMessage]:
    """Keep recent context; drop bulky ToolMessages from previous turns (their facts survive
    in the AI answers). Never splits an AI tool_call from its ToolMessages."""
    turn = _current_turn(messages)
    earlier = messages[: len(messages) - len(turn)]
    compact = [m for m in earlier
               if isinstance(m, HumanMessage) or (isinstance(m, AIMessage) and not m.tool_calls)]
    return [*compact[-MAX_HISTORY_MESSAGES:], *turn]


def _parse_tool_content(msg: ToolMessage) -> dict[str, Any]:
    artifact = getattr(msg, "artifact", None)
    if isinstance(artifact, dict) and isinstance(artifact.get("structured_content"), dict):
        data = artifact["structured_content"]
        return data.get("result", data) if set(data) == {"result"} else data
    content = msg.content
    text = content if isinstance(content, str) else "".join(
        c.get("text", "") if isinstance(c, dict) else str(c) for c in content
    )
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {"ok": True, "results": data}
    except (json.JSONDecodeError, TypeError):
        ok = getattr(msg, "status", "success") != "error"
        return {"ok": ok, "text": text[:500]} if ok else \
            {"ok": False, "error": {"type": "ToolError", "message": text[:300]}}


def message_text(msg: AnyMessage) -> str:
    text = getattr(msg, "text", None)
    if isinstance(text, str):  # langchain-core >= 1.0: str property
        return str(text)
    if callable(text):  # older langchain-core
        return str(text())
    return msg.content if isinstance(msg.content, str) else ""


class AgentNodes:
    def __init__(
        self,
        llm: BaseChatModel | Sequence[BaseChatModel],
        tools: list[BaseTool],
        max_iterations: int,
    ) -> None:
        models = [llm] if isinstance(llm, BaseChatModel) else list(llm)
        self.tools = tools
        self.llm = with_tools_and_fallbacks(models, None)
        self.llm_with_tools = with_tools_and_fallbacks(models, tools)
        self.tool_node = ToolNode(tools, handle_tool_errors=True)
        self.max_iterations = max_iterations

    # 1 ------------------------------------------------------------------
    async def process_input(self, state: AgentState) -> dict[str, Any]:
        human = _last_human(state.get("messages", []))
        text = message_text(human).strip() if human else ""
        return {
            "iteration_count": 0,
            "tool_calls": None,
            "tool_results": None,
            "errors": None if text else ["Empty query"],
            "final_response": "",
        }

    # 2 ------------------------------------------------------------------
    async def identify_intent(self, state: AgentState) -> dict[str, Any]:
        human = _last_human(state["messages"])
        return {"intent": classify_intent(message_text(human) if human else "")}

    # 3 ------------------------------------------------------------------
    async def plan_query(self, state: AgentState) -> dict[str, Any]:
        intent = state.get("intent", "general")
        return {"plan": PLAN_HINTS.get(intent, PLAN_HINTS["general"])}

    # 4 ------------------------------------------------------------------
    async def select_tools(self, state: AgentState) -> dict[str, Any]:
        iteration = state.get("iteration_count", 0)
        sys = system_prompt() + f"\nDetected intent: {state.get('intent')}\nPlan: {state.get('plan')}"
        history = _trim_history(state["messages"])
        if iteration >= self.max_iterations:
            log.info("iteration limit reached (%d); answering with gathered data", iteration)
            msgs = [SystemMessage(sys + "\n\n" + LIMIT_NOTE), *history,
                    HumanMessage(LIMIT_NOTE)]
            reply = await self.llm.ainvoke(msgs)
            return {"messages": [AIMessage(content=message_text(reply) or str(reply.content))],
                    "errors": [f"Stopped after {iteration} tool rounds (MAX_AGENT_ITERATIONS)"]}
        reply = await self.llm_with_tools.ainvoke([SystemMessage(sys), *history])
        return {"messages": [reply], "iteration_count": iteration + 1}

    # 5 ------------------------------------------------------------------
    async def execute_tools(self, state: AgentState) -> dict[str, Any]:
        ai = state["messages"][-1]
        assert isinstance(ai, AIMessage) and ai.tool_calls
        result = await self.tool_node.ainvoke({"messages": [ai]})  # parallel execution
        tool_msgs: list[ToolMessage] = list(result["messages"])

        # retry transient failures once
        by_id = {tc["id"]: tc for tc in ai.tool_calls}
        retried: set[str] = set()
        for i, tm in enumerate(tool_msgs):
            data = _parse_tool_content(tm)
            err_type = (data.get("error") or {}).get("type") if not data.get("ok", True) else None
            if tm.status == "error" or err_type in TRANSIENT_ERRORS:
                tc = by_id.get(tm.tool_call_id)
                if tc is None:
                    continue
                log.info("retrying tool %s once", tc["name"])
                again = await self.tool_node.ainvoke(
                    {"messages": [AIMessage(content="", tool_calls=[tc])]}
                )
                tool_msgs[i] = again["messages"][0]
                retried.add(tm.tool_call_id)

        infos: list[ToolCallInfo] = []
        results: list[dict[str, Any]] = []
        errors: list[str] = []
        for tm in tool_msgs:
            tc = by_id.get(tm.tool_call_id, {"name": tm.name or "?", "args": {}, "id": ""})
            data = _parse_tool_content(tm)
            ok = tm.status != "error" and data.get("ok", True) is not False
            err = None
            if not ok:
                err = redact(str((data.get("error") or {}).get("message") or data.get("text") or
                                 "tool failed"))[:300]
                errors.append(f"{tc['name']}: {err}")
            infos.append(ToolCallInfo(id=tm.tool_call_id, name=tc["name"], args=dict(tc["args"]),
                                      status="success" if ok else "error", error=err,
                                      retried=tm.tool_call_id in retried))
            results.append({"tool": tc["name"], "ok": ok, "data": data})
        return {"messages": tool_msgs, "tool_calls": infos, "tool_results": results,
                "errors": errors}

    # 6 ------------------------------------------------------------------
    async def process_results(self, state: AgentState) -> dict[str, Any]:
        """Light bookkeeping; results are already in messages for the LLM."""
        return {}

    # 7 ------------------------------------------------------------------
    async def generate_response(self, state: AgentState) -> dict[str, Any]:
        last = state["messages"][-1] if state.get("messages") else None
        text = message_text(last).strip() if isinstance(last, AIMessage) else ""
        if not text:
            text = ("Sorry, I couldn't produce an answer for that. "
                    "Try rephrasing or being more specific.")
        return {"final_response": text}

    # routing ------------------------------------------------------------
    @staticmethod
    def route_after_input(state: AgentState) -> Literal["identify_intent", "generate_response"]:
        return "generate_response" if state.get("errors") else "identify_intent"

    @staticmethod
    def route_after_select(state: AgentState) -> Literal["execute_tools", "generate_response"]:
        last = state["messages"][-1]
        if isinstance(last, AIMessage) and last.tool_calls:
            return "execute_tools"
        return "generate_response"
