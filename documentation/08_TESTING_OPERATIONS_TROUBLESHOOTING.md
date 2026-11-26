# 08 · Testing, Operations & Troubleshooting

## 1. Test strategy

```
           ┌──────────────────────────────────────────────┐
  scripts/ │ Real network / real LLM (manual, not in CI)   │  smoke_tmdb, mcp_check, agent_cli, ui_check
           └──────────────────────────────────────────────┘
           ┌──────────────────────────────────────────────┐
  tests/   │ Agent behaviour: graph + ScriptedLLM          │  test_agent_graph.py   (15)
           │ Integration: real MCP session in memory       │  test_mcp_tools.py     (9)
           │ Unit: services with MockTransport             │  test_services.py      (14)
           │ Unit: HTTP client with respx                  │  test_tmdb_client.py   (15)
           └──────────────────────────────────────────────┘   total: 53, fully offline
```

### 1.1 Run

```bash
pytest                       # all
pytest -q tests/test_mcp_tools.py -v
pytest -k retry              # just retry-related tests
ruff check . --exclude .venv
```

`pyproject.toml` sets `asyncio_mode = "auto"`, `pythonpath = ["."]` and `testpaths = ["tests"]`.

### 1.2 What each file covers

| File | Covers |
|---|---|
| `test_tmdb_client.py` | Bearer header and base URL; param cleaning (None dropped, lists comma-joined, bools); 401/403/404/422 map to typed errors **without retry**; token never in error text; 429 + `Retry-After` then success; 429 exhausted → `TMDBRateLimited`; 5xx retried N+1 times; transport error retried; invalid JSON; missing token; redaction regexes; `SecretStr` repr |
| `test_services.py` | Image URL helpers and size validation; summary mapping and overview truncation; genre cache hit (one HTTP call); name/alias/id resolution for movie and TV; unknown genre error; discover param building (`with_genres`, dates, votes, `with_cast`); `DiscoverFilters` validation; bad sort rejected; `append_to_response` and details mapping (runtime, directors, trailer); crew job and department merge |
| `test_mcp_tools.py` | All 34 tools registered with descriptions and schemas; 5 resources, 4 prompts, prompt rendering, resource read; trimmed payload keys; genre names reach TMDB as ids; `TMDBNotFound` and `InvalidInput` envelopes; schema validation (`isError`); director filter; two-actor intersection |
| `test_agent_graph.py` | Direct answer; parallel tool calls and the LLM seeing both results; iteration cap with forced answer and error note; transient failure retried once and marked `retried`; persistent failure reported; multi-turn memory, per-turn reset and history trimming; thread isolation; intent classification (8 cases) |

### 1.3 Offline guarantee
`tests/conftest.py` has an **autouse** fixture that patches `socket.socket.connect` (AF_INET/AF_INET6) and `socket.getaddrinfo` to raise `RuntimeError`. A test that tries to reach the internet fails immediately.

### 1.4 Test doubles
- `Recorder`: callable for `httpx.MockTransport`. It serves canned JSON by path, returns 404 for unknown paths, and records requests (`calls_to(path)`).
- `ScriptedLLM`: a `BaseChatModel` that returns scripted AIMessages, gives every tool call a unique id per call, and records the input messages. `bind_tools` returns itself.
- Fake tools: `StructuredTool`s with call counters and configurable failure counts.

### 1.5 Adding a test for a new tool
1. Add canned JSON for its TMDB path to `DEFAULT_ROUTES` (or pass `Recorder({...})`).
2. Use the `open_session` fixture: `async with open_session() as s: r = await call(s, "new_tool", {...})`.
3. Assert the envelope and payload shape, and check `recorder.calls_to(...)` for outgoing params.

---

## 2. Manual and live verification

| Script | Network | Purpose |
|---|---|---|
| `scripts/test_tmdb_endpoints.py [--only names] [--show-json]` | TMDB | Original raw endpoint smoke test |
| `scripts/smoke_tmdb.py` | TMDB | 14 service-layer checks |
| `scripts/mcp_check.py --transport stdio\|http` | TMDB | Lists tools, resources and prompts; calls 8 tools including 2 expected errors; converts to LangChain tools |
| `scripts/agent_cli.py [queries...] [--transport]` | TMDB + Gemini | Runs the agent and prints the answer, intent, iterations, tool calls and errors |
| `scripts/ui_check.py` | TMDB | AppTest render of 8 page cases |
| `scripts/ui_chat_check.py` | TMDB + Gemini | Runs `app.py` plus a real chat turn |

---

## 3. Operations

### 3.1 Processes and ports
| Process | Command | Port |
|---|---|---|
| MCP server | `python -m mcp_server --transport http` | 8765 (`/mcp`) |
| Streamlit | `streamlit run app.py` | 8501 |

Check the server: `curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8765/mcp` returns **406**, which is expected for a plain GET and means it's up. **000** means it's down.

### 3.2 Logs
- Server and app log to **stderr**: `timestamp LEVEL logger: message`.
- Set `LOG_LEVEL=DEBUG` for more detail. httpx and httpcore stay at WARNING on purpose, because they would log full URLs.
- Useful lines:
  - `WARNING tmdb.client: TMDB transport error on /path (attempt n)`: a network reset, being retried.
  - `WARNING tmdb.client: TMDB 429 on /path`: rate limited.
  - `WARNING mcp_server: tool X failed: ...`: a domain error returned to the client.
  - `INFO mcp_client.client: MCP connected via http; 34 tools`
  - `INFO agent.nodes: iteration limit reached (n)`

### 3.3 Security checklist
- [x] `.env` gitignored; `.env.example` has placeholders only.
- [x] Secrets are `SecretStr`, used only in `tmdb/client.py` (header) and `agent/llm.py`.
- [x] Root log filter redacts Bearer tokens, `AIza…` keys, JWTs and `key=/token=` (messages **and** tracebacks).
- [x] TMDB error messages redacted at construction; tool error payloads redacted again.
- [x] Settings page shows booleans only.
- [x] Server binds to 127.0.0.1 by default. **Add auth before exposing it.**
- [x] All TMDB strings HTML-escaped in custom HTML.

Quick leak check after a session:
```bash
python -m mcp_server --transport http 2> server.log &
# ...use the app...
grep -E "eyJ[A-Za-z0-9_-]{10,}|AIza[0-9A-Za-z_-]{20,}" server.log || echo "no secrets found"
```

---

## 4. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `TMDBServerError: Network error talking to TMDB (ConnectError)`; many `transport error` warnings | ISP or network resets TLS to `api.themoviedb.org` (seen ~75% of the time in India) | VPN, or DNS 1.1.1.1 / 8.8.8.8; raise `TMDB_MAX_RETRIES`. Test with `curl -I https://api.themoviedb.org/3` |
| `TMDBAuthError (401)` | Wrong token type or expired token | Use the long **v4 Read Access Token** in `TMDB_API_READ_ACCESS_TOKEN` |
| "AI model is busy right now (high demand)" | Gemini 503 | Wait, or adjust `LLM_FALLBACK_MODELS` / `LLM_MODEL` |
| "took too long to respond" | Gemini 504 or timeout | Raise `LLM_TIMEOUT_SECONDS`; try a lite model |
| `404 … model … no longer available` | Model retired for your key | List models: `python -c "from google import genai; ..."`; set `LLM_MODEL` |
| `GEMINI_API_KEY is not configured` | Missing key | Add it to `.env` |
| "MCP server is not reachable" | Server down, wrong port, or autostart off | `python -m mcp_server --transport http`; check `MCP_PORT`; `MCP_AUTOSTART_SERVER=true` |
| `Address already in use` on 8765 | Old server still running | `pkill -f "mcp_server --transport http"` or change `MCP_PORT` |
| stdio client hangs or gets garbage | Something printed to stdout | Never `print()` in server code; log to stderr |
| `Error in standalone SSE writer … ClosedResourceError` | Client disconnected | Benign |
| `GET /mcp 406` in the server log | Liveness probe | Expected |
| `Attempted to exit cancel scope in a different task` | Opening an MCP session in an async pytest fixture | Open it inside the test (see the `open_session` factory) |
| Stale data in the UI | `cache_data` TTL is 10 min | Settings → "Clear UI cache" |
| `UserWarning … temperature will be ignored` | Gemini lite models use fixed sampling | Harmless |
| Agent answer says it stopped early | Reached `MAX_AGENT_ITERATIONS` | Raise it, or ask a narrower question |
| `ModuleNotFoundError: config` when running a script | Ran from the wrong directory | Run from the project root (scripts add the root to `sys.path`) |

---

## 5. Extending safely

| Task | Steps |
|---|---|
| New TMDB endpoint | Add a method to the relevant `tmdb/*_service.py` using `self._c.get(...)` (never a new HTTP client) and map it to a model |
| New MCP tool | Add `@mcp.tool()` in `mcp_server/tools/<area>_tools.py` with `Annotated` + `Field` params and a clear docstring; wrap the body in `run_tool` and trim the output with `limit_page`. It is discovered automatically by the client and agent |
| New LLM provider | Add `def _openai(s, model)` to `agent/llm.py` and register it in `_PROVIDERS`; add its key to settings as `SecretStr` |
| New page | Add `frontend/<page>.py` with `render()`; register it in `app.py` `PAGES`; fetch data only with `call_tool()` |
| Persistent memory | Pass `checkpointer=SqliteSaver(...)` to `build_graph` |
