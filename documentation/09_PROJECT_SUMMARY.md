# 09 · Project Summary

## Elevator pitch (30 seconds)
MoviesVault is a movie and TV discovery app with an AI agent. You ask questions in plain English, and a LangGraph agent running on Gemini plans and calls tools over a **real Model Context Protocol connection**. The tools come from a standalone FastMCP server that wraps TMDB through a resilient, typed, async service layer. A cinematic Streamlit UI shows the answers and every MCP tool the agent used. Even the browse pages fetch through MCP, so the UI never touches the TMDB API.

## What it does
- Answers multi-step questions: *top sci-fi after 2015*, *Nolan's best films*, *movies like Interstellar*, *films with both DiCaprio and Tom Hardy*, *compare Inception vs Interstellar*, *trending TV*, *cast, crew and trailer for a film*, *recommendations from genres*.
- Browse pages: Home (trending, popular, top-rated, TV), Discover (filters and paging), Details (cast, crew, trailers, recommendations, reviews, providers), People (bio and credits), Compare (side by side), Settings (status, booleans only).
- Reusable MCP server with **34 tools, 5 resources and 4 prompts** over **stdio and Streamable HTTP**.

## Architecture at a glance
```
Streamlit UI ─► LangGraph agent (Gemini + fallbacks) ─┐
             └► Sync MCP client (background loop) ────┴─► MCP (HTTP/stdio) ─► FastMCP server ─► TMDB service layer ─► TMDB
```

## By the numbers
| Metric | Value |
|---|---|
| MCP tools / resources / prompts | 34 / 5 / 4 |
| Transports | 2 (stdio, Streamable HTTP) |
| Agent nodes | 7, with one loop and two conditional edges |
| Streamlit pages | 7 |
| Offline tests | 53 (network blocked), all passing |
| Live checks | 14/14 service smoke, both MCP transports, 9 example query types, 8 UI render cases |
| HTTP code paths to TMDB | **1** (`TMDBClient.request`) |
| Retry layers | 4 (HTTP, MCP reconnect, tool retry, LLM fallback) |

## Key engineering highlights
1. **A real protocol boundary:** the agent and UI reach data only through MCP, and the TMDB secret stays on the server.
2. **Resilience by layer:** typed errors, `Retry-After`, a separate backoff policy for transport resets (built after diagnosing ISP-level TLS resets), session reconnect, tool retry once, LLM fallback models, and friendly UI messages.
3. **LLM-friendly API design:** genre **names** resolved on the server, trimmed payloads, `limit` and pagination on every list, and in-band structured errors the model can correct itself from.
4. **Async inside a sync UI:** one background event loop and an owner-task session pattern that respects anyio's structured concurrency.
5. **Agent control:** explicit intent and plan nodes, parallel tool calls, an iteration cap with a forced answer, per-turn state resets, history trimming and `thread_id` memory.
6. **Security:** `SecretStr`, redaction in exceptions, payloads and logs (including tracebacks), localhost bind, HTML escaping.
7. **Testing:** a real MCP client↔server in memory, a scripted LLM for graph tests, mocked transports, and a socket guard.

## Problems solved (short list)
MCP SDK version conflict · ~75% TMDB TLS resets · JSON-array endpoints · crew department merge bug · retired and hanging Gemini models · Gemini 503/504 · ungrounded answer details · anyio cancel-scope errors · no network namespace for tests · Streamlit sync/async gap · stale sessions in tools · per-turn state leakage · context growth · Streamlit API deprecations. See [05](05_PROBLEMS_AND_DECISIONS.md).

## Tech stack
Python 3.12 · MCP Python SDK / FastMCP · LangGraph · LangChain · langchain-mcp-adapters · Google Gemini (langchain-google-genai) · httpx · Pydantic v2 · pydantic-settings · Uvicorn · Streamlit · pytest · pytest-asyncio · respx · ruff · TMDB API.

## Resume bullets
- Built an **agentic movie-discovery platform** in which a **LangGraph** agent (Gemini) calls **34 TMDB tools** through a **real MCP client/server** (FastMCP, stdio and Streamable HTTP), with a Streamlit UI that shows each tool call.
- Designed a **resilient async HTTP layer** (httpx) with typed errors, `Retry-After`-aware backoff, transport-reset handling, TTL caching and secret redaction. It kept the app reliable on a network that reset ~75% of TLS connections to TMDB.
- Made the tools **LLM-friendly**: server-side genre-name resolution, trimmed payloads, pagination and structured self-correctable errors, which cut context size and invalid calls.
- Implemented **agent safeguards**: parallel tool execution, retry-once policy, iteration caps with forced answers, multi-turn memory per thread, and multi-model LLM fallbacks behind a provider factory.
- Wrote **53 offline tests**, including in-memory MCP sessions and a scripted LLM for graph behaviour, with a socket guard that blocks network access.

## Where to go next
Streaming responses · persistent checkpointer (SQLite/Postgres) · auth on the MCP HTTP endpoint · TMDB token-bucket rate limiter · eval suite with golden trajectories · OpenTelemetry/LangSmith tracing · `outputSchema` on every tool · Docker Compose (server + app).

*This product uses the TMDB API but is not endorsed or certified by TMDB.*
