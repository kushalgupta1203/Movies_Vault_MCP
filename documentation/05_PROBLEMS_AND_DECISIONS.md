# 05 · Problems Faced & Decisions Made

Part A lists **real problems from the build**: symptom → root cause → fix → lesson. Part B records **design decisions** in a lightweight ADR (Architecture Decision Record) format: context, options, decision, consequences.

---

# Part A: Problems faced

### P1. Dependency conflict: `mcp>=2.0` vs `langchain-mcp-adapters`
- **Symptom:** installing the LangChain stack printed `Uninstalling mcp-2.3.0 … Successfully installed mcp-1.30.0`.
- **Root cause:** `langchain-mcp-adapters` 0.3.x needs the 1.x MCP SDK; the original `requirements.txt` asked for `mcp[cli]>=2.0,<3.0`.
- **Fix:** pinned `mcp[cli]>=1.30,<2.0` and added pinned LangChain/LangGraph ranges. The FastMCP API we use is stable in 1.x.
- **Lesson:** pin to what the resolver actually installs, and check integration libraries before choosing a major version.

### P2. TMDB connections reset about 75% of the time
- **Symptom:** `TMDBServerError: Network error talking to TMDB (ConnectError)`; `curl` alternated between `Recv failure: Connection reset by peer` and `401`; `[Errno 104] Connection reset by peer` from urllib.
- **Investigation:**
  - Plain TLS to `google.com` and `pypi.org` always worked.
  - Probing all 4 TMDB IPs: each failed most of the time and succeeded sometimes. ALPN and TLS-version variations didn't help.
  - A handshake to the same IP with a different SNI was refused (CloudFront).
  - **Conclusion:** the connection was being reset on the network path (consistent with ISP SNI filtering of TMDB in India), not in our code.
- **Fix:**
  - Transport errors now retry with a **short linear delay** (`min(0.25·(n+1), 2s)`) instead of exponential backoff, because resets are instant and random.
  - `TMDB_MAX_RETRIES` default raised from 3 to **6**, configurable.
  - One shared `AsyncClient`: once a TLS connection gets through, keep-alive reuses it, so most later requests skip the risky handshake.
  - Troubleshooting docs recommend a VPN or a different DNS server.
- **Result:** the 14/14 smoke test and all agent queries pass despite the resets. Logs show `transport error (attempt 1..5)` followed by success.
- **Lesson:** separate the network from the code (control hosts, raw sockets, curl) before changing application logic, and tune the retry policy per failure type.

### P3. `/configuration/languages` returns a JSON array
- **Symptom:** the first draft assumed every TMDB response is an object and accessed `data["_list"]`.
- **Root cause:** `/configuration/languages` and `/configuration/countries` return a top-level **array**.
- **Fix:** `_parse_json` accepts `dict | list`; `request()` returns `Any`; services handle the type.

### P4. Smoke script crashed on single objects
- **Symptom:** `TypeError: object of type 'MediaDetails' has no len()`.
- **Fix:** count items only for lists and dicts; treat models as 1. A small bug, but it showed that the smoke output needed to handle both list and single-object results.

### P5. Director filmography returned the wrong films
- **Symptom:** "Nolan, crew, department=Directing, sort by rating" returned *The Odyssey, Oppenheimer, Insomnia* and missed *Interstellar, The Dark Knight, Inception*.
- **Root cause:** crew credits are de-duplicated per title (Nolan is Writer, Producer *and* Director on most of them). The merge combined **jobs** but kept only the **first department** ("Writing"), so the Directing filter dropped them.
- **Fix:** merge departments as well (`"Production, Writing, Directing"`); the filter matches by substring and treats "director" as "directing". Locked in by `test_crew_credits_merge_jobs_and_departments` and `test_director_filmography_filter`.
- **Lesson:** de-duplication has to merge *every* attribute you later filter on.

### P6. Gemini model availability
- **Symptom:** `404 NOT_FOUND: models/gemini-2.5-flash is no longer available to new users`. `gemini-3.8-flash` hung past 90 s.
- **Fix:** listed the models the key can access (`client.models.list()`), tested short prompts with a timeout, and chose `gemini-3.5-flash` as the default. The model is set by `LLM_MODEL`.
- **Lesson:** model ids change; keep them in configuration, never in code.

### P7. Gemini 503 "high demand" and 504 DEADLINE_EXCEEDED
- **Symptom:** the comparison query failed mid-run; later two queries failed with 503.
- **Fix:**
  - `LLM_FALLBACK_MODELS` (default `gemini-3.5-flash-lite,gemini-3.1-flash-lite`) chained with LangChain `with_fallbacks`; `max_retries=1` per model so fallbacks start quickly.
  - `LLM_TIMEOUT_SECONDS` raised to 120.
  - `friendly_error()` turns 503/504/429/MCP errors into readable messages. Raw stack traces are logged (redacted), never shown.
- **Result:** the headless chat test was answered by the fallback model while the primary was busy.

### P8. LangChain `.text()` deprecation
- **Symptom:** `LangChainDeprecationWarning: Calling .text() as a method is deprecated`.
- **Fix:** `message_text()` checks `isinstance(text, str)` first (property, langchain-core ≥1.0) and only calls it if it's callable (older versions).

### P9. The comparison answer included facts not from tools
- **Symptom:** the first comparison table included composers, "key themes" and named soundtrack tracks that no tool had returned.
- **Fix:** tightened the system prompt: *"Never invent titles, ratings, dates, numbers or ids; base factual claims on tool results only (brief, clearly-general commentary is fine)."*
- **Lesson:** grounding has to be stated explicitly, and tool outputs should contain the fields you want quoted.

### P10. anyio "Attempted to exit cancel scope in a different task"
- **Symptom:** all 9 MCP tool tests errored at teardown.
- **Root cause:** the in-memory MCP session was opened in an **async fixture**. pytest-asyncio runs fixture setup and teardown in different tasks, and anyio's structured concurrency forbids that.
- **Fix:** the fixture now returns an **async context manager factory** (`open_session()`), and each test opens it with `async with` inside its own body.
- **Same root cause in production:** `MCPClientManager` uses a dedicated **owner task** that enters and exits the transport contexts, so `connect()` and `close()` can be called from anywhere.

### P11. No way to cut the network for tests
- **Symptom:** `unshare -rn` → `Operation not permitted` (no user namespaces).
- **Fix:** an autouse fixture patches `socket.socket.connect` (for INET/INET6) and `socket.getaddrinfo` to raise. Any real network attempt fails the test, which proves "pytest passes without network access". Unix sockets and in-memory streams still work.

### P12. Streamlit sync model vs async MCP
- **Problem:** Streamlit reruns synchronously; MCP sessions are async and tied to one loop. `asyncio.run()` per rerun would create a new loop each time, orphan the session, and slow everything down.
- **Fix:** `AsyncRunner`, one daemon event-loop thread, plus `run_coroutine_threadsafe`, shared through `st.cache_resource`.

### P13. Tools held a stale session after reconnect
- **Problem:** LangChain tools created by the adapter keep a reference to the session object. After a reconnect, that object is dead.
- **Fix:** `_SessionProxy` is passed in place of the session. Its `call_tool` forwards to `MCPClientManager.call_tool_raw`, which reconnects and retries once.

### P14. Per-turn state leaking across turns
- **Problem:** with `operator.add` reducers and a checkpointer, `tool_calls` from turn 1 were still present in turn 2.
- **Fix:** a custom `accumulate` reducer where `None` means reset. `process_input` returns `tool_calls=None`, `tool_results=None`, `errors=None`. Tested by `test_multi_turn_memory_and_per_turn_reset`.

### P15. LLM context growing with old tool outputs
- **Problem:** multi-turn chats would resend every earlier ToolMessage (large JSON).
- **Fix:** `_trim_history` keeps earlier Human messages and final AI text (up to 40) and drops earlier tool calls and ToolMessages. It never splits an AIMessage with tool calls from its ToolMessages, which Gemini rejects. The facts survive in the earlier AI answers.

### P16. Streamlit API deprecation
- `use_container_width=True` → replaced with `width="stretch"` across the frontend (Streamlit 1.67).

### P17. Development environment quirks (tooling, not product)
- Multi-line `python -c "…"` and heredoc commands were collapsed into one line by the agent's shell, causing `IndentationError`s and timeouts. Newly written files sometimes appeared in the shell a moment late.
- **Workaround:** write small script files, use single-line `-c`, and add a short `sleep` before running freshly written files.

### P18. Benign noise in logs
- `GET /mcp 406`: our liveness probe (expected).
- `Error in standalone SSE writer … ClosedResourceError`: the MCP SDK logging a client disconnect. Documented so nobody chases it.

---

# Part B: Design decisions (ADR style)

### D1. Real MCP boundary with two processes (not in-process function calls)
- **Context:** the spec requires the agent to call tools through a real MCP connection, with a reusable server.
- **Options:** (a) import the services directly into the agent; (b) in-process MCP (memory streams); (c) a separate server process over HTTP or stdio.
- **Decision:** (c) by default (HTTP), with stdio as an option. In-memory is used **only in tests**.
- **Consequences:** + reusable by any MCP host, process isolation, the secret stays in the server. − an extra process and serialisation overhead (milliseconds, against TMDB latency of hundreds of milliseconds).

### D2. Streamable HTTP as the app default
- **Why:** the server can be started on its own, shared between the app, Inspector and other clients, and survives Streamlit reloads. stdio would restart the server whenever the client process restarts.
- **Autostart** (`MCP_AUTOSTART_SERVER`) keeps the convenience of a single command.

### D3. Non-chat pages also go through MCP
- **Why:** this enforces the rule that Streamlit never calls TMDB, gives one data path to test and secure, and keeps the UI free of HTTP and auth logic.
- **Cost:** browsing depends on the MCP server being up. Mitigated by autostart and clear errors.

### D4. One `request()` method with custom retry (no tenacity)
- **Why:** it needs status → typed error mapping, `Retry-After` handling, a different delay for transport errors, and sanitised messages, all in one readable place. Tests can disable backoff (`backoff_base=0`).

### D5. Structured in-band errors (`{"ok": false, "error": …}`)
- **Why:** the LLM can read and fix them (an invalid genre comes back with the list of valid ones); the agent can tell transient from permanent errors; the UI can map `type` to a friendly message; the server never crashes.
- **Trade-off:** strict MCP clients that rely only on `isError` won't flag domain errors. Validation errors still use `isError`.

### D6. Trimmed, LLM-friendly payloads
- **Why:** raw TMDB JSON is large and noisy. Small models reduce tokens, latency and cost, and leave less room for hallucination. `limit` parameters let the LLM ask for exactly what it needs.
- **Trade-off:** some fields aren't available (for example, the full crew list). Detail tools give more depth when needed.

### D7. Genre names resolved on the server
- **Why:** LLMs often guess genre ids wrong. A cached lookup with aliases (sci-fi, scifi, thrillers, romcom, …) and TV-specific mappings makes calls reliable. Unknown names return the valid list so the model can self-correct.

### D8. Custom LangGraph graph (not the prebuilt ReAct agent)
- **Why:** explicit intent and plan nodes, a retry-once policy, `ToolCallInfo` bookkeeping, a forced answer at the iteration cap, and per-turn resets. Each is a node or edge you can test.
- **Trade-off:** more code than `create_react_agent`.

### D9. Rule-based intent classification
- **Options:** LLM classifier, embeddings, regex rules.
- **Decision:** regex. Zero latency and cost, deterministic, unit-tested. The intent only adds a *hint*; the LLM still chooses tools, so a misclassification just means a less specific hint.

### D10. Retry policy split across layers
| Layer | Policy |
|---|---|
| TMDB HTTP | up to 6 retries (network, 429, 5xx) |
| MCP session | reconnect once |
| Agent tool call | retry once for transient error types |
| LLM | 1 retry per model, then fallback models |
- **Why:** each layer handles the failures it understands, and total retries stay bounded.

### D11. MemorySaver for conversation memory
- **Why:** built-in, zero setup, keyed by `thread_id`, and separate from `st.session_state` as the spec requires.
- **Trade-off:** memory is lost on restart. Swapping in `SqliteSaver` or `PostgresSaver` is a one-line change.

### D12. Our own session manager instead of `MultiServerMCPClient`
- **Why:** a persistent session (no new session per call), reconnect control, a sync bridge, and only the discovered tools exposed. We still use the official adapter for the LangChain conversion, so schemas are preserved exactly.

### D13. LLM provider factory and fallbacks
- **Why:** change the provider or model through env only; add providers without touching MCP code; survive provider overload.

### D14. Caching strategy
| Cache | Scope | TTL | Why |
|---|---|---|---|
| Genres, configuration, languages, countries | server memory | 1 h | static data, used on every list mapping |
| UI tool results | Streamlit `cache_data` | 10 min | avoid repeat calls across reruns; failures not cached |
| MCP session, agent | `cache_resource` | process | expensive, stateful objects |

### D15. stdlib logging with a redaction filter
- **Why:** one filter covers every library (httpx, mcp, langchain, uvicorn) and also rewrites traceback text. Logs go to stderr for stdio MCP. httpx is set to WARNING because it logs full URLs.

### D16. Offline tests at three levels
- Unit (client and services with mock transports), integration (a real MCP session in memory), and graph behaviour (scripted LLM). Real-network checks live in `scripts/` so CI stays deterministic.

### D17. Custom HTML poster cards instead of `st.image` grids
- **Why:** clickable cards with deep links, hover effects, a placeholder for missing images, and a responsive CSS grid. All TMDB text is HTML-escaped.

### D18. Sensible "highly rated" defaults
- The system prompt tells the model to use `sort_by=vote_average.desc` together with `min_votes≥300`. Without the vote floor, top lists are full of obscure titles rated 10/10 by three people.
