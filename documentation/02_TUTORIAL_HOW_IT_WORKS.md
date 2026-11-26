# 02 · Tutorial: How MoviesVault Works, End to End

This tutorial follows **one real question** from the browser to TMDB and back. At each layer it shows which file runs, what data moves, and why the code is shaped that way.

> **The question:** *"Movies where Leonardo DiCaprio and Tom Hardy both appear"*
>
> We use this one because it needs several steps: resolve two names to ids, fetch credits, and intersect the results. One tool call can't answer it.

---

## Part 0: The mental model

Five layers, each with one job:

| Layer | Folder | Job | Knows about |
|---|---|---|---|
| UI | `frontend/`, `app.py` | Render pages, collect input, show tool calls | MCP client and agent only |
| Agent | `agent/` | Decide which tools to call, loop, write the answer | LangChain tools (doesn't know they are MCP) |
| MCP client | `mcp_client/` | Hold the MCP session, discover tools, run async code from sync code | MCP protocol |
| MCP server | `mcp_server/` | Expose tools, resources and prompts; validate input; trim output; never crash | TMDB services |
| Service layer | `tmdb/` | Talk HTTP to TMDB safely and map JSON to typed models | TMDB REST API |

The main rule: **data only flows down through these layers.** Streamlit never imports `tmdb`.

---

## Part 1: The user types in the chat (`frontend/chat.py`)

```python
prompt = st.chat_input("Ask about movies, TV shows or people…")
...
result = get_agent().invoke(prompt, ss["thread_id"])
```

What happens:

1. Streamlit **reruns the whole script** on every interaction. That is how Streamlit works. Anything expensive has to be cached, or it gets rebuilt on every rerun.
2. `get_agent()` is wrapped in `@st.cache_resource`, so a single `MovieAgent` (and a single MCP session) is shared across reruns and users.
3. `ss["thread_id"]` is a UUID kept in `st.session_state`. It is the key LangGraph's memory uses to remember this conversation. Clicking **New conversation** creates a new UUID, which starts a fresh memory.
4. `invoke(...)` is **synchronous**, but the agent is async. The bridge between them is in Part 2.

---

## Part 2: Sync → async bridge (`mcp_client/client.py → AsyncRunner`)

```python
class AsyncRunner:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

    def run(self, coro, timeout=180):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)
```

**Why it's built this way.** An MCP session is a long-lived async object tied to the event loop it was created on. The obvious approach, `asyncio.run()` on every Streamlit rerun, would create a new loop each time and break the session. So the process owns **one background event loop thread**. All MCP and agent coroutines are submitted to it, and the Streamlit thread waits on the result.

`MovieAgent.invoke()` is just:

```python
return get_runner().run(self.ainvoke(query, thread_id), timeout=300)
```

---

## Part 3: The LangGraph agent runs (`agent/graph.py`, `agent/nodes.py`)

The graph:

```
START → process_input ─┬─(empty query)────────────────────────────► generate_response → END
                       └─► identify_intent → plan_query → select_tools ─┬─(no tool calls)─► generate_response
                                                            ▲            └─(tool calls)─► execute_tools
                                                            └──────── process_results ◄──────────┘
```

### 3.1 `process_input`

Resets the **per-turn** fields: `iteration_count=0`, and `tool_calls`, `tool_results` and `errors` set to `None`. A custom reducer turns `None` into "reset to an empty list", so tool calls from the previous question don't leak into this one. `messages` keeps accumulating because the conversation history is meant to persist.

### 3.2 `identify_intent`: rules, no LLM call

```python
("people_intersection", re.compile(r"\b(both|together|and)\b.*\b(appear|star|act|...)", re.I))
```

Our query matches **`people_intersection`**. Rules are used here because classification would otherwise cost an extra LLM round trip (latency and money) and add an extra point of failure. The intent is only a *hint*. A wrong guess doesn't break anything, because the LLM still sees every tool.

### 3.3 `plan_query`

Looks up the hint for the intent (`agent/prompts.py → PLAN_HINTS`):

> *"Two (or more) people: search_people for EACH name in parallel, then either discover_movies with filters.with_cast=[id1,id2] … or get_person_movie_credits(role='cast', limit=200) for each and intersect by id."*

### 3.4 `select_tools`: the LLM decides

The node builds:

- `SystemMessage` = base rules + today's date + `Detected intent` + `Plan`
- the trimmed history (earlier turns keep only Human and AI text; bulky tool outputs are dropped)
- the current turn

Then it calls `llm_with_tools.ainvoke(...)`. `llm_with_tools` is Gemini with **all 34 MCP tools bound** (their JSON schemas come straight from the server), wrapped in `.with_fallbacks([...lite models])`.

On the first round, Gemini returns an `AIMessage` with **two parallel tool calls**:

```json
[{"name": "search_people", "args": {"query": "Leonardo DiCaprio"}},
 {"name": "search_people", "args": {"query": "Tom Hardy"}}]
```

`route_after_select` sees tool calls and goes to `execute_tools`.

### 3.5 `execute_tools`

```python
result = await self.tool_node.ainvoke({"messages": [ai]})   # parallel
```

LangGraph's `ToolNode` runs both calls **concurrently**. Each call is a LangChain `StructuredTool` created by `langchain-mcp-adapters`, and calling it sends an **MCP `tools/call`** request (Part 4).

After the calls, the node:

1. Parses each `ToolMessage` (structured content first, JSON text second).
2. If a call failed with a **transient** type (`TMDBServerError`, `TMDBRateLimited`, `ConnectionError`, `InternalError`), it **retries that call once**.
3. Records `ToolCallInfo{name, args, status, error, retried}`. The UI shows this list.

### 3.6 Loop

`process_results → select_tools` again. Gemini now sees the ids (6193 and 2524) and makes the next calls, for example:

```
discover_movies({"filters": {"with_cast": [6193, 2524]}})
get_person_movie_credits({"person_id": 6193, "role": "cast"})
get_person_movie_credits({"person_id": 2524, "role": "cast"})
```

On the third round it has enough data and answers in plain text ("Inception (2010), The Revenant (2015)"), with no tool calls. The graph routes to `generate_response`, which copies that text into `final_response`.

**Safety valve:** if `iteration_count` reaches `MAX_AGENT_ITERATIONS` (6), `select_tools` calls the LLM **without tools** and with a "budget exhausted, answer now" note. It also adds a warning to `errors`. The agent always ends with an answer.

### 3.7 Memory

The graph is compiled with `MemorySaver`. Because the config carries `{"thread_id": ...}`, a follow-up like *"which of those has the higher rating?"* sees the earlier turn.

---

## Part 4: MCP client → server (`mcp_client/client.py`)

`MCPClientManager` owns the session:

```python
async def _own_session(self):
    async with AsyncExitStack() as stack:
        read, write, _ = await stack.enter_async_context(streamable_http_client(self.url, http_client=http))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        self._session = session
        self._ready.set_result(None)
        await self._stop.wait()       # keep contexts open in THIS task
```

Key points:

- **One owner task.** The MCP SDK uses anyio, and anyio requires a context manager to be exited in the same task that entered it. A dedicated task opens the transport, waits on a stop event, and closes everything when the event fires.
- **Tool discovery.** After `initialize()`, it pages through `list_tools()` and keeps the list. Only tools that actually exist on the server become LangChain tools.
- **Reconnect.** `call_tool_raw` catches transport and session errors, reconnects once, and retries.
- **`_SessionProxy`.** The adapter's LangChain tools hold a "session" object. Ours is a small proxy whose `call_tool` forwards to the manager, so tools keep working after a reconnect.

On the wire (Streamable HTTP), each call is a JSON-RPC message POSTed to `/mcp`:

```json
{"jsonrpc":"2.0","id":7,"method":"tools/call",
 "params":{"name":"search_people","arguments":{"query":"Tom Hardy"}}}
```

---

## Part 5: The MCP server handles the call (`mcp_server/`)

### 5.1 Registration

```python
@mcp.tool()
async def search_people(
    query: Annotated[str, Field(min_length=1, max_length=200, description="Person name.")],
    page: Annotated[int, Field(ge=1, le=500)] = 1,
    limit: Annotated[int, Field(ge=1, le=20)] = 5,
) -> dict[str, Any]:
    """Find actors, directors and other people by name. Returns ids and known-for titles."""
```

FastMCP builds the tool's **JSON Schema** from the type hints and `Field` constraints, and uses the **docstring** as its description. The LLM reads both. Bad input (for example `movie_id=-5`) is rejected by validation before our code runs.

### 5.2 `run_tool`: never crash

```python
async def run_tool(name, fn):
    try:
        return {"ok": True, **to_jsonable(await fn(await get_services()))}
    except TMDBError as exc:                 return error_payload(type(exc).__name__, str(exc))
    except (ValueError, ValidationError) as exc: return error_payload("InvalidInput", ...)
    except Exception:                         return error_payload("InternalError", ...)
```

Every tool returns `{"ok": true, ...}` or `{"ok": false, "error": {"type", "message"}}`. The LLM can read the error and correct itself, for example by fixing a genre name after seeing the list of valid ones.

### 5.3 Genre names → ids (in `discover_movies`)

If the LLM sends `genres: ["Sci-Fi"]`, `MiscService.resolve_genres` maps it through an alias table to "science fiction", then to **878** using the **cached** `/genre/movie/list`. TV has different genre names ("Sci-Fi & Fantasy" = 10765), so TV has its own aliases. Unknown names raise `ValueError` with the list of valid genres, which becomes an `InvalidInput` result.

---

## Part 6: Service layer → TMDB (`tmdb/`)

### 6.1 One request method

```python
async def request(self, method, path, params=None):
    for attempt in range(max_retries + 1):
        try:
            resp = await self._client.request(method, path, params=_clean_params(params))
        except httpx.TransportError:
            ...  # short delay, retry
        else:
            if resp.status_code < 400: return self._parse_json(resp)
            error = self._map_error(resp, path)
            if resp.status_code not in {429, 500, 502, 503, 504}: raise error
            ...  # honor Retry-After (capped at 30 s), else exponential backoff with jitter
```

- **Auth:** `Authorization: Bearer <v4 token>` is set **once** on the shared `httpx.AsyncClient`.
- **Params:** `None` values are dropped, booleans become `"true"`/`"false"`, and lists become `"a,b"` (TMDB's AND syntax for `with_genres` and `with_cast`).
- **Errors:** 401/403 → `TMDBAuthError`, 404 → `TMDBNotFound`, 429 → `TMDBRateLimited`, 5xx → `TMDBServerError`, bad JSON or other codes → `TMDBResponseError`. Every message passes through `redact()`.
- **Connection reuse:** one client per process, so TCP and TLS connections are reused. This mattered on our network (Part 8).

### 6.2 Mapping to small models

`to_media_summary()` turns a raw TMDB movie into:

```json
{"id": 27205, "media_type": "movie", "title": "Inception", "year": 2010,
 "rating": 8.4, "vote_count": 40800, "popularity": 30.1,
 "overview": "Cobb, a skilled thief… (≤280 chars)", "genres": ["Action","Science Fiction"],
 "poster_url": "https://image.tmdb.org/t/p/w342/....jpg", "backdrop_url": "...w780..."}
```

Raw TMDB results carry about 15 fields plus long text. The summary is smaller and uses readable genre names instead of ids, which keeps the LLM's context small and its answers grounded.

### 6.3 Credits intersection data

`PeopleService.combined_credits(person_id, "movie")` removes duplicates per title. For crew credits it **merges jobs and departments**, so Nolan's *Interstellar* becomes `role="Producer, Writer, Director"`, `department="Production, Writing, Directing"`. Without the department merge, a "Directing" filter missed most of his films (a real bug we fixed, see [05](05_PROBLEMS_AND_DECISIONS.md)).

---

## Part 7: Back up to the UI

1. The agent returns `AgentResult(response, tool_calls, intent, iterations, errors)`.
2. `chat.py` shows the Markdown answer, a `st.status` box listing each tool with ✅ or ⚠️, and the **"🛠️ MCP tools used (N)"** expander with exact arguments and retry flags.
3. The message (including its tool calls) is appended to `st.session_state["chat_history"]` so it re-renders on later reruns. This UI history is **separate** from the agent's LangGraph memory.

---

## Part 8: The non-chat pages (same pipeline, no LLM)

Home, Discover, Details, People and Compare call tools **directly through MCP**:

```python
@st.cache_data(ttl=600)
def _cached_call(name, args_json): return get_mcp().call(name, json.loads(args_json))

res = call_tool("discover_movies", filters={...}, limit=20)
```

- The arguments are serialised to sorted JSON to make a stable cache key.
- **Failures are not cached.** If `ok` is false, the cache is cleared so the next rerun tries again.
- Poster cards are HTML links (`movie_details?id=…&type=movie`, `people?id=…`). The details pages read `st.query_params`.

---

## Part 9: Try it yourself

1. Start the server: `python -m mcp_server --transport http`.
2. Watch its log while running `python scripts/agent_cli.py "Compare Inception and Interstellar"`. You'll see four `CallToolRequest` lines: two searches, then two detail calls (each pair runs in parallel).
3. Stop the server and refresh the app. Calls fail with friendly messages instead of tracebacks, and Settings shows 🔴. With autostart on, a reload brings the server back.
4. Open the Inspector, call `discover_movies` with `{"filters":{"genres":["NotAGenre"]}}`, and look at the structured `InvalidInput` error.
5. Set `MAX_AGENT_ITERATIONS=1` and ask a two-actor question. The agent stops after one round and still answers, with a note in `errors`.
