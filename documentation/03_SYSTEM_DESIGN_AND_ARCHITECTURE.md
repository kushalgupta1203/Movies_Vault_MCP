# 03 · System Design & Architecture

## 1. Goals and constraints

### 1.1 Functional goals
- Answer natural-language questions about movies, TV and people, including multi-step ones (intersecting two people's credits, comparisons).
- Browse pages (home, discover, details, people, compare) that need no LLM.
- Expose the data layer as a **standalone MCP server** that any MCP client can use.

### 1.2 Hard constraints (from the spec)
| Constraint | How the design meets it |
|---|---|
| Streamlit never calls TMDB | `frontend/` imports only `mcp_client` and `agent`; data passes through MCP |
| Server runs standalone over stdio **and** Streamable HTTP | `python -m mcp_server --transport stdio|http` |
| No secrets in logs, UI or errors | `SecretStr`, a redacting log filter, sanitised exception messages, a boolean-only status page |
| One reusable HTTP method | `TMDBClient.request()`; every service goes through it |
| Typed, async, Pydantic v2 | Throughout |

### 1.3 Non-functional goals
- **Resilience:** degrade gracefully when TMDB, Gemini or the MCP server misbehave.
- **Small LLM context:** trimmed payloads and capped result counts.
- **Testability:** every layer runs offline with mocked transports.
- **Extensibility:** add an LLM provider, tool or page without touching other layers.

---

## 2. High-level architecture

```
                         ┌──────────────────────────────────────────────┐
  Browser ◄──websocket──►│ Streamlit process (app.py)                    │
                         │  frontend/*  pages (sync, rerun model)        │
                         │     │ chat                 │ other pages      │
                         │     ▼                      ▼                  │
                         │  MovieAgent           SyncMCPClient           │
                         │  (LangGraph)          .call(name,args)        │
                         │     │ LangChain tools      │                  │
                         │     └────────┬─────────────┘                  │
                         │              ▼                                │
                         │   MCPClientManager (single ClientSession)     │
                         │   on AsyncRunner: 1 background event loop     │
                         └──────────────┬───────────────────────────────┘
                                        │ JSON-RPC 2.0 over Streamable HTTP (POST /mcp)
                                        │   or stdio (child process)
                         ┌──────────────▼───────────────────────────────┐
                         │ MCP server process (python -m mcp_server)     │
                         │  FastMCP: 34 tools · 5 resources · 4 prompts  │
                         │  run_tool(): validate → call → trim → {ok,..} │
                         │              ▼                                │
                         │  TMDBServices (one shared TMDBClient)         │
                         │   movies · tv · people · search · discover    │
                         │   trending · misc (TTL cache)                 │
                         └──────────────┬───────────────────────────────┘
                                        │ HTTPS, Bearer v4 token, retries
                                        ▼
                              api.themoviedb.org/3
```

**Two processes, one protocol boundary.** The MCP boundary separates *reasoning and presentation* from *data access*. It is a real process and network boundary, which is the point of the project. The server can be reused by Claude Desktop, the Inspector, Kiro or another agent without any change.

---

## 3. Component design

### 3.1 Config (`config/`)
- `Settings(BaseSettings)` reads `.env` using the existing variable names as aliases (`TMDB_API_READ_ACCESS_TOKEN`, `GEMINI_API_KEY`, …).
- Secrets are `SecretStr`. `.get_secret_value()` is called in only two places: the TMDB client's header and the Gemini factory.
- `get_settings()` is wrapped in `lru_cache`, so settings are built once per process.
- `config_status()` returns `{name: bool}` for the Settings page.
- `logging.py`: a `RedactingFilter` on the root handler rewrites both the message and the traceback text with regexes for `Bearer …`, `AIza…`, JWT-shaped strings and `key=|token=`. httpx and httpcore loggers are raised to WARNING because they log full URLs. Output goes to **stderr**, which keeps stdio MCP safe.

### 3.2 TMDB service layer (`tmdb/`)

```
TMDBServices
 ├── client: TMDBClient ── request(method, path, params) ◄── the only HTTP code
 ├── misc: MiscService ── TTLCache (genres, configuration, languages, countries)
 │                        resolve_genres(), watch providers, collections
 ├── movies / tv  (BaseService: media_list(), media_details(), credits())
 ├── people       (details, combined_credits with merge, images, search)
 ├── search       (movie, tv, multi, collection, company, keyword)
 ├── discover     (DiscoverFilters → TMDB params; genre names resolved)
 └── trending     (movie/tv/person × day/week)
```

| Concern | Design |
|---|---|
| Lifecycle | `TMDBClient` is an async context manager; `open()` is idempotent; one `httpx.AsyncClient` per process |
| Timeouts | connect 5 s, read 15 s |
| Retries | 429/500/502/503/504 and transport errors; `TMDB_MAX_RETRIES` (6) |
| Backoff | `min(0.5·2^n, 8) + jitter`; `Retry-After` honored (capped at 30 s); transport errors use a short linear delay (≤2 s) because resets are usually transient |
| Errors | typed hierarchy under `TMDBError`; messages redacted at construction |
| JSON | accepts an object **or an array** (`/configuration/languages` returns an array) |
| Mapping | `models.py`: `MediaSummary`, `MediaDetails`, `PersonSummary`, `PersonDetails`, `Credits`, `Video`, `Review`, `PersonCredit`, `Page[T]` |
| Images | `image_url(path, size)`: `None` for a missing path; sizes validated (poster w342/w500, backdrop w780/w1280, profile w185) |
| Trimming | overview ≤ 280 chars (1200 in details), `total_pages` capped at 500 (TMDB's limit), ratings rounded |
| Detail fetch | `append_to_response=credits,videos` gives one request instead of three |

### 3.3 MCP server (`mcp_server/`)
- `server.py → build_server()` creates `FastMCP("moviesvault", instructions=…, lifespan=…)` and registers tools, resources and prompts.
- The **lifespan** opens the TMDB services at startup (logging a warning if that fails, without crashing) and closes them on shutdown.
- `common.py` holds a module-level, lazily created `TMDBServices` behind an `asyncio.Lock` (double-checked), plus `set_services()` so tests can inject a mocked one.
- `run_tool()` is the error boundary (see the tutorial). `limit_page()` cuts lists down to the `limit` argument.
- Tool modules: movies (11), TV (9), people (4), search (1), discovery (4), trending (3), misc (2), **34 in total**.
- Resources (`cinemcp://…`): movie genres, TV genres, languages, api info, capabilities (built from `list_tools()` at runtime).
- Prompts: recommendation, comparison, research, filmography. Each is a parameterised instruction that names the right tools.

### 3.4 MCP client (`mcp_client/client.py`)

| Piece | Responsibility |
|---|---|
| `AsyncRunner` | One daemon thread running `loop.run_forever()`. `run(coro)` uses `run_coroutine_threadsafe`. Refuses to be called from its own thread (that would deadlock) |
| `MCPClientManager` | Owner task for the transport and session contexts; `connect()` / `close()` / `reconnect()`; paginated `list_tools`; `call_tool_raw` with one reconnect and retry; `read_resource`, `list_prompts`, `list_resources` |
| `_SessionProxy` | The "session" handed to `convert_mcp_tool_to_langchain_tool`; forwards to the manager so it survives reconnects |
| `parse_tool_result` | Prefers `structuredContent` and unwraps FastMCP's `{"result": …}`; falls back to JSON text |
| `server_is_up` / `ensure_http_server` | Liveness probe (any HTTP response counts) plus background `Popen` of the server, polled for up to 20 s |
| `SyncMCPClient` | Sync facade for Streamlit. `call()` never raises; it returns `{"ok": False, "error": …}` |

### 3.5 Agent (`agent/`)

```
AgentState (TypedDict)
  messages        Annotated[list, add_messages]   ← persists across turns
  intent, plan    str
  tool_calls      Annotated[list, accumulate]     ← None resets (per-turn)
  tool_results    Annotated[list, accumulate]
  errors          Annotated[list, accumulate]
  iteration_count int
  final_response  str
```

| Node | Type | Purpose |
|---|---|---|
| `process_input` | pure | reset per-turn fields; validate non-empty |
| `identify_intent` | pure (regex) | 9 intents plus `general` |
| `plan_query` | pure | intent → planning hint |
| `select_tools` | LLM + tools | the decision point; at the cap, calls the LLM without tools |
| `execute_tools` | ToolNode | parallel calls, one retry for transient errors, records `ToolCallInfo` |
| `process_results` | pure | hook (results already live in messages) |
| `generate_response` | pure | last AI text → `final_response`; fallback apology if empty |

- **LLM factory** (`llm.py`): a `_PROVIDERS` registry `{name: factory(settings, model)}`. `get_chat_models()` returns the primary plus fallbacks, and `with_tools_and_fallbacks()` binds tools to each model and chains them. Adding OpenAI or Anthropic means adding one factory function; the MCP code doesn't change.
- **Memory:** `MemorySaver`, keyed by `thread_id`. `recursion_limit=60` is a second guard on top of `MAX_AGENT_ITERATIONS`.
- **Context control:** `_trim_history` keeps up to 40 earlier Human/AI text messages and drops earlier tool calls and ToolMessages. It never splits a tool call from its result, which providers reject.

### 3.6 Frontend (`frontend/`)
- `app.py`: `st.navigation` with 7 `st.Page`s; injects CSS; warms the MCP session.
- `components.py`: `get_mcp()` (`cache_resource`, autostart + connect), `get_agent()`, `call_tool()` (`cache_data` with a 600 s TTL, failures never cached), poster grid HTML with a placeholder, stat cards, pills, friendly error mapping.
- Styles: charcoal background, gold `#E5B13A` and red `#C8102E` accents, a responsive CSS grid (`auto-fill, minmax(150px,1fr)`, 110 px on mobile).

---

## 4. Key flows

### 4.1 Chat request (sequence)

```
User        Streamlit     AsyncRunner   LangGraph      MCPClient      MCP Server     TMDB
 │ question ──►│ invoke() ──►│ ainvoke ───►│ select_tools(LLM)          │              │
 │             │             │             │ tool_calls ─► call_tool ──►│ tools/call ─►│ GET
 │             │             │             │   (parallel)               │ run_tool     │
 │             │             │             │◄── ToolMessages ◄──────────│◄─ {ok,..} ◄──│
 │             │             │             │ select_tools(LLM) … until no tool calls  │
 │◄── answer + tool list ◄───│◄── AgentResult                                         │
```

### 4.2 Browse page request
`call_tool()` → `st.cache_data` hit? Return it. Otherwise `SyncMCPClient.call` → runner → manager → `tools/call` → `run_tool` → service → `TMDBClient.request`.

### 4.3 Startup
1. `streamlit run app.py` → `get_mcp()`.
2. If transport is http and autostart is on: `server_is_up()`? If not, `Popen(python -m mcp_server --transport http)` and poll.
3. `connect()`: the owner task opens the transport, `initialize()`, `list_tools()` (34).
4. The first chat call builds the graph: LangChain tools from the discovered MCP tools, then the LLMs, then `build_graph()`.

---

## 5. Contracts

### 5.1 Tool result envelope
```json
{"ok": true,  "...payload..."}
{"ok": false, "error": {"type": "TMDBNotFound|TMDBAuthError|TMDBRateLimited|TMDBServerError|TMDBResponseError|InvalidInput|InternalError", "message": "<redacted>"}}
```
Paged lists: `{"ok": true, "page": 1, "total_pages": 14, "total_results": 271, "results": [...]}`.

### 5.2 Why errors are in-band and not `isError`
Input-schema violations are still reported by MCP as `isError` (FastMCP's validation). Domain errors are in-band so that (a) the UI and LLM can branch on `error.type`, (b) the agent's retry logic can tell transient errors from permanent ones, and (c) results stay machine-readable in `structuredContent`.

---

## 6. Concurrency model

| Where | Model |
|---|---|
| Streamlit | One script thread per session, synchronous. Calls block on `future.result(timeout)` |
| AsyncRunner | One event loop thread for the whole process. All MCP and agent I/O runs here, so a single `ClientSession` is shared safely |
| LangGraph ToolNode | Concurrent tool calls inside that loop (`asyncio` tasks) |
| MCP server | Uvicorn + anyio. Each request is handled concurrently and shares one `httpx.AsyncClient` (connection pool) |
| Locks | `asyncio.Lock` for lazy service creation (server) and for `connect()` (client); `threading.Lock` for runner creation |

---

## 7. Failure handling matrix

| Failure | Detected at | Behaviour |
|---|---|---|
| TMDB connection reset or timeout | `TMDBClient.request` | Fast retries (up to 6). Then `TMDBServerError`, returned as `{ok:false}` |
| TMDB 429 | same | Wait `Retry-After` (≤30 s), retry |
| TMDB 401/404 | same | No retry; typed error |
| Bad tool input | FastMCP validation / `ValueError` | `isError` or `InvalidInput`; the LLM corrects itself |
| Unexpected exception in a tool | `run_tool` | `InternalError`; logged with a redacted traceback; server keeps running |
| MCP session dropped | `call_tool_raw` | Reconnect once, retry |
| MCP server down | `connect()` | `ConnectionError`; UI shows "MCP server is not reachable"; autostart on next load |
| Transient tool failure in the agent | `execute_tools` | Retry once; then `status=error`, shown in the UI |
| Gemini 503/504/429 | LangChain | `with_fallbacks` to lite models; then a friendly message |
| Agent loops forever | `iteration_count` | Forced answer with no tools at `MAX_AGENT_ITERATIONS` |
| Empty query | `process_input` | Goes straight to `generate_response` (apology) |

---

## 8. Security design
- **Secrets** live only in `.env` (gitignored), are loaded as `SecretStr`, and are used in two places.
- **Redaction** happens at three levels: the exception constructor (`TMDBError`), the tool error payload, and the root log filter (including tracebacks).
- **The server holds the TMDB secret.** MCP clients never see the token. The token is server-side only, which the `cinemcp://api/info` resource states.
- **Network exposure:** the default bind is `127.0.0.1`. There is no auth on the MCP endpoint, so don't bind to `0.0.0.0` without adding a token verifier or a reverse proxy.
- **XSS:** poster-grid HTML escapes every TMDB string with `html.escape`.
- **Input validation:** Pydantic bounds on every tool parameter (page 1–500, limit 1–20, ids > 0, query length ≤ 200).

---

## 9. Performance and cost
- **Fewer TMDB calls:** `append_to_response`; genre, config and language TTL cache (1 h); UI `cache_data` (10 min).
- **Fewer LLM tokens:** trimmed payloads (about 12 fields per item, 280-char overviews), `limit` parameters, earlier tool outputs dropped from history, rule-based intent (no extra LLM call).
- **Latency:** parallel tool calls; keep-alive connection pool; one persistent MCP session instead of a session per call.

---

## 10. Scaling and evolution

| Need | Change |
|---|---|
| Multiple app instances | Run the MCP server as a shared service; use `stateless_http=True` or sticky sessions behind a load balancer |
| Shared conversation memory | Swap `MemorySaver` for `SqliteSaver` or `PostgresSaver` (same interface) |
| Shared cache | Replace `TTLCache` with Redis; UI cache becomes Redis-backed |
| Rate-limit protection | Token bucket in `TMDBClient` (TMDB allows about 40–50 req/s) |
| Auth on MCP | FastMCP `token_verifier` / OAuth (`auth_server_provider`), or an API gateway |
| More providers | Add to `_PROVIDERS` in `agent/llm.py` |
| More tools | Add a function in `mcp_server/tools/*.py`; it is discovered automatically |
| Observability | LangSmith tracing (already installed with LangChain), OpenTelemetry on httpx, structured JSON logs |
| Streaming answers | `graph.astream_events` and `st.write_stream` |
