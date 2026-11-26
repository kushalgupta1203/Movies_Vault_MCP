"""LangGraph agent: routing, iteration limit, retry, memory, intent (fake LLM + fake tools)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import pytest
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import StructuredTool

from agent.graph import build_graph
from agent.nodes import classify_intent


class ScriptedLLM(BaseChatModel):
    """Returns scripted AIMessages in order; records the messages it saw."""

    script: list[AIMessage]
    seen: list[list[BaseMessage]] = []
    idx: int = 0
    repeat_last: bool = False

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ScriptedLLM":  # type: ignore[override]
        return self

    def _next(self, messages: list[BaseMessage]) -> ChatResult:
        self.seen.append(list(messages))
        if self.idx >= len(self.script):
            msg = self.script[-1] if self.repeat_last else AIMessage(content="(no more script)")
        else:
            msg = self.script[self.idx]
        self.idx += 1
        # give every tool call a unique id per invocation
        if msg.tool_calls:
            msg = AIMessage(content="", tool_calls=[
                {**tc, "id": f"{tc['id']}-{self.idx}"} for tc in msg.tool_calls
            ])
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def _generate(self, messages: list[BaseMessage], stop: list[str] | None = None,
                  run_manager: CallbackManagerForLLMRun | None = None, **kw: Any) -> ChatResult:
        return self._next(messages)

    async def _agenerate(self, messages: list[BaseMessage], stop: list[str] | None = None,
                         run_manager: AsyncCallbackManagerForLLMRun | None = None, **kw: Any) -> ChatResult:
        return self._next(messages)


def tc(name: str, args: dict[str, Any], id_: str = "c") -> dict[str, Any]:
    return {"name": name, "args": args, "id": id_, "type": "tool_call"}


def make_tools(fail_times: dict[str, int] | None = None) -> tuple[list[StructuredTool], dict[str, int]]:
    calls: dict[str, int] = {}
    fails = dict(fail_times or {})

    async def search_people(query: str) -> str:
        calls["search_people"] = calls.get("search_people", 0) + 1
        ids = {"Leonardo DiCaprio": 6193, "Tom Hardy": 2524}
        return json.dumps({"ok": True, "results": [{"id": ids.get(query, 1), "name": query}]})

    async def get_movie_details(movie_id: int) -> str:
        calls["get_movie_details"] = calls.get("get_movie_details", 0) + 1
        if fails.get("get_movie_details", 0) > 0:
            fails["get_movie_details"] -= 1
            return json.dumps({"ok": False, "error": {"type": "TMDBServerError", "message": "boom"}})
        return json.dumps({"ok": True, "id": movie_id, "title": "Inception", "rating": 8.4})

    tools = [
        StructuredTool.from_function(coroutine=search_people, name="search_people",
                                     description="Find people"),
        StructuredTool.from_function(coroutine=get_movie_details, name="get_movie_details",
                                     description="Movie details"),
    ]
    return tools, calls


async def run(graph: Any, text: str, thread: str = "t1") -> dict[str, Any]:
    return await graph.ainvoke({"messages": [("user", text)]},
                               config={"configurable": {"thread_id": thread}})


async def test_direct_answer_without_tools() -> None:
    llm = ScriptedLLM(script=[AIMessage(content="Hello!")])
    tools, calls = make_tools()
    out = await run(build_graph(llm, tools, max_iterations=3), "hi")
    assert out["final_response"] == "Hello!"
    assert out["tool_calls"] == [] and calls == {}
    assert out["iteration_count"] == 1


async def test_parallel_tool_calls_then_answer() -> None:
    llm = ScriptedLLM(script=[
        AIMessage(content="", tool_calls=[tc("search_people", {"query": "Leonardo DiCaprio"}, "a"),
                                          tc("search_people", {"query": "Tom Hardy"}, "b")]),
        AIMessage(content="Inception and The Revenant."),
    ])
    tools, calls = make_tools()
    out = await run(build_graph(llm, tools, max_iterations=5),
                    "Movies where DiCaprio and Tom Hardy both appear")
    assert out["intent"] == "people_intersection"
    assert calls["search_people"] == 2
    assert [c["name"] for c in out["tool_calls"]] == ["search_people", "search_people"]
    assert all(c["status"] == "success" for c in out["tool_calls"])
    assert out["final_response"] == "Inception and The Revenant."
    # the LLM saw both tool results on its second call
    assert sum(isinstance(m, ToolMessage) for m in llm.seen[1]) == 2


async def test_iteration_limit_stops_loop() -> None:
    llm = ScriptedLLM(script=[AIMessage(content="", tool_calls=[tc("get_movie_details", {"movie_id": 1})])],
                      repeat_last=True)
    # after limit, the unbound call still returns a tool-call message from the script;
    # the node converts it to a plain answer, so we script a final text explicitly:
    llm.script = [llm.script[0]] * 2 + [AIMessage(content="Here is what I found.")]
    tools, calls = make_tools()
    out = await run(build_graph(llm, tools, max_iterations=2), "details of Inception")
    assert calls["get_movie_details"] == 2
    assert out["iteration_count"] == 2
    assert out["final_response"] == "Here is what I found."
    assert any("MAX_AGENT_ITERATIONS" in e for e in out["errors"])


async def test_transient_tool_failure_retried_once() -> None:
    llm = ScriptedLLM(script=[
        AIMessage(content="", tool_calls=[tc("get_movie_details", {"movie_id": 27205})]),
        AIMessage(content="Inception is rated 8.4."),
    ])
    tools, calls = make_tools(fail_times={"get_movie_details": 1})
    out = await run(build_graph(llm, tools, max_iterations=4), "details of Inception")
    assert calls["get_movie_details"] == 2
    rec = out["tool_calls"][0]
    assert rec["status"] == "success" and rec["retried"] is True


async def test_persistent_failure_reported() -> None:
    llm = ScriptedLLM(script=[
        AIMessage(content="", tool_calls=[tc("get_movie_details", {"movie_id": 27205})]),
        AIMessage(content="Sorry, TMDB is unavailable."),
    ])
    tools, calls = make_tools(fail_times={"get_movie_details": 5})
    out = await run(build_graph(llm, tools, max_iterations=4), "details of Inception")
    assert calls["get_movie_details"] == 2  # original + one retry
    assert out["tool_calls"][0]["status"] == "error"
    assert out["errors"] and "boom" in out["errors"][0]
    assert out["final_response"].startswith("Sorry")


async def test_multi_turn_memory_and_per_turn_reset() -> None:
    llm = ScriptedLLM(script=[
        AIMessage(content="", tool_calls=[tc("search_people", {"query": "Tom Hardy"})]),
        AIMessage(content="Found Tom Hardy."),
        AIMessage(content="You asked about Tom Hardy."),
    ])
    tools, _ = make_tools()
    graph = build_graph(llm, tools, max_iterations=4)
    await run(graph, "who is Tom Hardy", thread="mem")
    out2 = await run(graph, "what did I ask?", thread="mem")
    assert out2["final_response"] == "You asked about Tom Hardy."
    assert out2["tool_calls"] == []  # reset per turn
    texts = [m.content for m in llm.seen[-1] if isinstance(m.content, str)]
    assert "who is Tom Hardy" in texts and "Found Tom Hardy." in texts
    # bulky ToolMessages from earlier turns are trimmed from LLM context
    assert not any(isinstance(m, ToolMessage) for m in llm.seen[-1])


async def test_separate_threads_isolated() -> None:
    llm = ScriptedLLM(script=[AIMessage(content="one"), AIMessage(content="two")])
    tools, _ = make_tools()
    graph = build_graph(llm, tools, max_iterations=2)
    await run(graph, "first", thread="A")
    await run(graph, "second", thread="B")
    texts = [m.content for m in llm.seen[-1] if isinstance(m.content, str)]
    assert "first" not in texts


@pytest.mark.parametrize(("text", "intent"), [
    ("Compare Inception and Interstellar", "comparison"),
    ("Movies where Leonardo DiCaprio and Tom Hardy both appear", "people_intersection"),
    ("Movies similar to Interstellar", "similar"),
    ("Christopher Nolan's filmography", "filmography"),
    ("Trending TV shows", "trending"),
    ("Top 10 sci-fi movies after 2015", "discover"),
    ("Cast and trailer for Dune", "details"),
    ("hello", "general"),
])
def test_classify_intent(text: str, intent: str) -> None:
    assert classify_intent(text) == intent
