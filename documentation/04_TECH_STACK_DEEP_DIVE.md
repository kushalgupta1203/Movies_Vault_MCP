# 04 · Tech Stack Deep Dive

For each technology: **what it is → how it works → how MoviesVault uses it → gotchas we hit.**

| Layer | Technology | Version used |
|---|---|---|
| Language | Python | 3.12 |
| Protocol | Model Context Protocol (MCP) | spec 2025-06-18 family |
| MCP SDK | `mcp` (official Python SDK) + FastMCP | 1.30 |
| Agent framework | LangGraph | 1.2 |
| LLM abstraction | LangChain / langchain-core | 1.5 / 1.8 |
| MCP ↔ LangChain | langchain-mcp-adapters | 0.3 |
| LLM | Google Gemini via langchain-google-genai | gemini-3.5-flash (+ lite fallbacks) |
| HTTP | httpx (AsyncClient) | 0.28 |
| Data models | Pydantic v2 | 2.14 |
| Config | pydantic-settings + python-dotenv | 2.16 |
| ASGI server | Uvicorn (Starlette app produced by FastMCP) | via mcp |
| UI | Streamlit | 1.67 |
| Tests | pytest, pytest-asyncio, respx, httpx.MockTransport, Streamlit AppTest | 9.2 / 1.5 / 0.23 |
| Lint | ruff | 0.x |
| Data source | TMDB API v3 (v4 Bearer auth) | n/a |

---

## 1. Model Context Protocol (MCP)

### What it is
MCP is an open protocol (introduced by Anthropic in late 2024, now used across the industry) that standardises how an **LLM application (host/client)** connects to **external capabilities (servers)**. People often call it "USB-C for AI tools": you write a server once and any compliant client can use it.

### Core concepts
| Concept | Meaning | Who controls it | In MoviesVault |
|---|---|---|---|
| **Tools** | Functions the model can call, with a JSON Schema for input | Model-controlled | 34 TMDB tools |
| **Resources** | Read-only data addressed by URI | Application-controlled | `cinemcp://genres/movie`, … |
| **Prompts** | Reusable, parameterised message templates | User-controlled | 4 prompts |
| Sampling / Elicitation / Roots | Server asks the client for an LLM call, for user input, or for filesystem roots | n/a | Not used |

### How it works
- **Wire format:** JSON-RPC 2.0 (requests with an `id`, responses, notifications).
- **Lifecycle:** `initialize` (version and capability negotiation) → `notifications/initialized` → normal operation (`tools/list`, `tools/call`, `resources/list`, `resources/read`, `prompts/list`, `prompts/get`) → shutdown.
- **Transports:**
  - **stdio:** the client spawns the server as a child process; newline-delimited JSON on stdin/stdout. Simple and local, with no port, which is why logs **must** go to stderr.
  - **Streamable HTTP:** one endpoint (`/mcp`). The client POSTs JSON-RPC; the server replies with JSON or an SSE stream; an optional GET opens a server→client SSE channel. Sessions are tracked with the `Mcp-Session-Id` header, and DELETE ends a session. It replaced the older HTTP+SSE transport.
- **Tool results** contain `content` (text, image, … blocks), optional `structuredContent` (JSON matching an `outputSchema`), and an `isError` flag.

### How we use it
- The server supports both transports through one flag. The app defaults to HTTP so the server can be shared and run independently.
- Tool return type `dict[str, Any]` → FastMCP sends both a JSON text block and `structuredContent`. Our client reads `structuredContent` first.

### Gotchas
- In the server log, `GET /mcp → 406 Not Acceptable` comes from our liveness probe (a plain GET without SSE `Accept` headers). It's expected; any HTTP response means the server is up.
- "Error in standalone SSE writer … ClosedResourceError" appears when a client disconnects. It is benign.

---

## 2. FastMCP (inside the `mcp` SDK)

### What it is
A high-level, decorator-based API for building MCP servers (`from mcp.server.fastmcp import FastMCP`), similar in feel to FastAPI.

### How it works
- `@mcp.tool()` inspects the function signature. Type hints and `Annotated[..., Field(...)]` become a Pydantic model, which becomes the JSON Schema. The docstring becomes the description. On call, arguments are validated, then the (sync or async) function runs, then the return value is serialised.
- `@mcp.resource("scheme://path")` and `@mcp.prompt()` work the same way.
- `mcp.run("stdio" | "streamable-http")`. For HTTP it builds a Starlette app (`streamable_http_app()`) and runs it with Uvicorn on `host:port`, path `/mcp`.
- `lifespan=` is an async context manager for startup and shutdown resources.

### How we use it
```python
mcp = FastMCP("moviesvault", instructions=..., host=..., port=..., lifespan=lifespan)
tools.register_all(mcp); resources.register_all(mcp); prompts.register_all(mcp)
```
Each tools module exports `register(mcp)`. This keeps modules testable and avoids import-time globals.

**Complex input:** `discover_movies(filters: DiscoverFilters, limit)`. `DiscoverFilters` is a Pydantic model with field descriptions and a `model_validator` (for example, `year_from <= year_to`), so the LLM sees a nested, documented schema.

---

## 3. LangChain (core)

### What it is
A framework of standard interfaces for LLM apps: chat models, messages, tools, runnables (LCEL), output parsers, callbacks.

### Concepts we rely on
| Concept | Use |
|---|---|
| `BaseChatModel` | `ChatGoogleGenerativeAI`; also our `ScriptedLLM` test double |
| Messages | `SystemMessage`, `HumanMessage`, `AIMessage(tool_calls=[...])`, `ToolMessage(tool_call_id, status, artifact)` |
| `bind_tools(tools)` | Sends the tool JSON schemas to the provider's function-calling API |
| `BaseTool` / `StructuredTool` | What the adapter creates from MCP tools |
| `Runnable.with_fallbacks([...])` | Tries the next model when one raises |
| `.text` | Unified text accessor for content-block messages (Gemini returns a **list** of blocks) |

### Gotchas
- In langchain-core 1.x, `message.text` is a **property**; calling `.text()` is deprecated. Our `message_text()` helper handles both forms.
- Gemini 3 "lite" models ignore `temperature` and log a warning about it. That is harmless.

---

## 4. langchain-mcp-adapters

### What it is
The official bridge that turns MCP tools into LangChain tools (and offers `MultiServerMCPClient`).

### How it works
`convert_mcp_tool_to_langchain_tool(session, tool)` returns a `StructuredTool` with:
- `name` / `description` / `args_schema` = the MCP tool's name, description and `inputSchema` (preserved exactly),
- a coroutine that calls `session.call_tool(name, args)`,
- `response_format="content_and_artifact"`: the content goes to the LLM, and `structuredContent` is attached as the ToolMessage `artifact`,
- `handle_tool_error`: an `isError` result becomes a `ToolMessage(status="error")` instead of an exception.

### How we use it
We call `convert_mcp_tool_to_langchain_tool` with our **`_SessionProxy`** instead of a raw session, for each tool returned by *our* `list_tools()`. Why not `MultiServerMCPClient`? It opens a **new session per tool call** when no session is passed in. That adds connection overhead to every call and gives us no control over reconnects or the sync bridge. Our approach keeps one persistent session, reconnects automatically, and exposes only tools that actually exist on the server.

---

## 5. LangGraph

### What it is
A library for building **stateful, cyclic** LLM workflows as graphs: nodes are functions, edges (including conditional ones) define control flow, a typed state is passed and merged with **reducers**, and **checkpointers** persist state.

### Concepts used
| Concept | In MoviesVault |
|---|---|
| `StateGraph(AgentState)` | TypedDict state |
| Reducers via `Annotated` | `add_messages` (append or replace by id); our `accumulate` (append, `None` resets) |
| `add_conditional_edges` | `route_after_input`, `route_after_select` |
| Cycle | `select_tools → execute_tools → process_results → select_tools` |
| `ToolNode` (langgraph.prebuilt) | Runs every tool call in the last AIMessage concurrently and returns ToolMessages |
| `MemorySaver` checkpointer | Saves state after each step, keyed by `thread_id` → multi-turn memory |
| `recursion_limit` | Hard cap on steps (60) as a backstop |

### Why a custom graph instead of `create_react_agent`
The spec asks for explicit `identify_intent` and `plan_query` nodes, typed per-turn bookkeeping (`tool_calls` with status and retry), a retry-once policy, and a forced final answer at the iteration limit. A custom graph makes each of those a visible, testable node.

---

## 6. Google Gemini (langchain-google-genai)

- `ChatGoogleGenerativeAI(model, google_api_key=SecretStr, temperature, timeout, max_retries)`.
- Supports native function calling, including **parallel** function calls in one response, which is how the agent searches two people at once.
- Responses arrive as content blocks (a list). Use `.text`.
- Operational facts we ran into: `gemini-2.5-flash` returned **404 "no longer available to new users"**; `gemini-3.8-flash` hung on our key; `gemini-3.5-flash` worked but sometimes returned **503 "high demand"** and **504 DEADLINE_EXCEEDED**. That is why we added fallbacks and a 120 s timeout.

**Provider factory:** `agent/llm.py` maps `LLM_PROVIDER` to a factory. Nothing in `mcp_server/` or `mcp_client/` knows which LLM is in use.

---

## 7. httpx

### What it is
A modern HTTP client with sync and **async** APIs, HTTP/1.1 and HTTP/2, connection pooling, fine-grained timeouts, and pluggable **transports**.

### How we use it
- One `httpx.AsyncClient(base_url=..., headers={"Authorization": "Bearer …"}, timeout=Timeout(15, connect=5))` per process, so connections stay alive and are reused.
- `transport=` is injectable. Tests pass `httpx.MockTransport(handler)`, so the real code path runs with no network.
- `httpx.TransportError` (ConnectError, ReadTimeout, RemoteProtocolError, …) is caught and retried.
- The MCP SDK itself uses httpx for Streamable HTTP. We pass our own client with a 120 s read timeout for long tool calls.

---

## 8. Pydantic v2 and pydantic-settings

- **Models** (`tmdb/models.py`): fast validation through the Rust core; `model_dump(mode="json", exclude_none=True)` produces small JSON; generics with `Page[T]`.
- **Validation in tools:** `Annotated[int, Field(ge=1, le=500)]` and similar give JSON Schema constraints plus runtime checks.
- **`model_validator(mode="after")`** for cross-field rules in `DiscoverFilters`.
- **pydantic-settings:** `BaseSettings` with `env_file`, `alias=` to keep the existing env names, `SecretStr` for secrets, and `extra="ignore"` so unknown variables don't break startup.

---

## 9. Streamlit

### How it works
Every interaction **reruns the script top to bottom**. State lives in `st.session_state`. Caching:
- `@st.cache_resource`: one shared object (connections, clients, models) per process. **Not copied.**
- `@st.cache_data(ttl=…)`: memoises a function by its arguments and returns a **copy**. Good for serialisable data.

Multipage apps use `st.navigation([st.Page(fn, url_path=…)])` and `st.switch_page`. `st.query_params` supports deep links.

### How we use it
| Need | Solution |
|---|---|
| One MCP session across reruns | `get_mcp()` in `cache_resource` |
| One agent and its memory | `get_agent()` in `cache_resource` |
| No repeated identical tool calls | `_cached_call(name, args_json)` in `cache_data(ttl=600)`; cache cleared on failure |
| Chat UI | `st.chat_message`, `st.chat_input`, `st.status`, `st.expander` |
| Clickable posters | Custom HTML `<a href="movie_details?id=…">` cards plus `st.query_params` |
| Theme | Injected CSS (dark radial background, gold accent, hover lift, responsive grid) |
| Headless tests | `streamlit.testing.v1.AppTest` |

**Gotcha:** `use_container_width` is deprecated in 1.67. We use `width="stretch"` instead.

---

## 10. asyncio, anyio and threads

- The MCP SDK is built on **anyio** (structured concurrency). Its rule that a cancel scope must be exited in the task that entered it drove two designs:
  1. the MCP client's **owner task**, which enters and exits the transport contexts in one task;
  2. tests open the in-memory session **inside the test function**, not in an async fixture (pytest-asyncio runs fixture setup and teardown in different tasks).
- `asyncio.run_coroutine_threadsafe` is the standard way to submit work from a plain thread (Streamlit's) to a loop running in another thread.

---

## 11. TMDB API

- REST, base `https://api.themoviedb.org/3`. **v4 read-access token** sent as `Authorization: Bearer` (works for v3 endpoints).
- Useful features: `append_to_response` (sub-resources in one call), `discover` filters (`with_genres` where comma = AND and pipe = OR, `primary_release_date.gte`, `vote_count.gte`, `with_cast`, `with_watch_providers` + `watch_region`), `trending/{type}/{window}`.
- Pagination: 20 per page, at most 500 pages.
- Images: `https://image.tmdb.org/t/p/{size}{file_path}`.
- Watch-provider data comes from JustWatch and needs attribution (shown in the UI and in `api_info`).

---

## 12. Testing tools

| Tool | Role |
|---|---|
| pytest + pytest-asyncio (`asyncio_mode=auto`) | async tests without decorators |
| respx | Mocks httpx at the route level; used for client retry and error tests |
| httpx.MockTransport | Injected into `TMDBServices` for service and MCP tests (`Recorder` serves canned JSON and records requests) |
| `mcp.shared.memory.create_connected_server_and_client_session` | Real MCP client↔server over in-memory streams |
| Fake chat model (`ScriptedLLM`) | Deterministic LangGraph tests |
| Socket guard fixture | Patches `socket.connect` and `getaddrinfo` so any network attempt fails the test |
| Streamlit AppTest | Headless page render (scripts) |

---

## 13. Installed but not used, and why

| Package | Status | Reason |
|---|---|---|
| `tenacity` | not used directly | The retry loop needs to honor `Retry-After`, map statuses to typed errors and use different delays per failure type. A small explicit loop is clearer than layered tenacity decorators. (google-genai uses tenacity internally.) |
| `loguru` | not used | stdlib `logging` lets one `Filter` redact *every* library's records, including tracebacks, and writes to stderr for stdio safety |
| `fastapi` | not used | FastMCP produces its own Starlette app; no extra REST API was needed |
| `orjson` | not used | Payloads are small; stdlib `json` is enough |
| `uvicorn` | used indirectly | Runs FastMCP's Streamable HTTP app |
