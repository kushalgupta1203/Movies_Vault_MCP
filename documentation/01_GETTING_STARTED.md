# 01 · Getting Started: How to Run MoviesVault MCP

This guide goes from a fresh clone to a running app, and shows how to check each layer on its own.

---

## 1. Prerequisites

| Requirement | Version / note |
|---|---|
| Python | **3.12** (the project targets 3.12 features and typing) |
| OS | Linux or macOS (Windows works with the usual path and venv differences) |
| TMDB account | Free. Get the **API Read Access Token (v4)** from <https://www.themoviedb.org/settings/api> |
| Google AI Studio key | For Gemini: <https://aistudio.google.com/apikey> |
| Node.js (optional) | Only for the MCP Inspector (`npx @modelcontextprotocol/inspector`) |
| Network | Must reach `api.themoviedb.org:443` and `generativelanguage.googleapis.com`. See [Troubleshooting](08_TESTING_OPERATIONS_TROUBLESHOOTING.md) if TMDB connections reset. |

---

## 2. Install

```bash
cd MoviesVault_MCP
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Main packages that get installed: `mcp[cli]` 1.x (FastMCP), `langchain`, `langchain-core`, `langgraph`, `langchain-mcp-adapters`, `langchain-google-genai`, `httpx`, `pydantic` v2, `pydantic-settings`, `python-dotenv`, `streamlit`, `pytest`, `pytest-asyncio`, `respx` and `ruff`.

> **Why `mcp` is pinned to `>=1.30,<2.0`:** `langchain-mcp-adapters` 0.3.x needs the 1.x MCP SDK. The original `>=2.0` pin conflicted with it, and pip resolved the conflict by downgrading to 1.30. The pin now matches what is actually installed. See [05](05_PROBLEMS_AND_DECISIONS.md).

---

## 3. Configure `.env`

```bash
cp .env.example .env
```

Then fill in the values. **Never commit `.env`** (it is in `.gitignore`).

### 3.1 Required variables

| Variable | Example | Purpose |
|---|---|---|
| `TMDB_API_READ_ACCESS_TOKEN` | `eyJhbGciOi...` (long JWT) | Sent as `Authorization: Bearer <token>` on every TMDB call |
| `GEMINI_API_KEY` | `AIza...` | Google Gemini key for the agent's LLM |

### 3.2 Optional variables (defaults shown)

| Variable | Default | Meaning |
|---|---|---|
| `TMDB_API_KEY` | (none) | v3 key. Only reported as configured or not; never sent (Bearer is used) |
| `TMDB_MAX_RETRIES` | `6` | Retries on 429, 5xx and network errors |
| `LLM_PROVIDER` | `gemini` | Selects the LLM factory (`gemini` or `google`) |
| `LLM_MODEL` | `gemini-3.5-flash` | Primary chat model |
| `LLM_FALLBACK_MODELS` | `gemini-3.5-flash-lite,gemini-3.1-flash-lite` | Tried in order if the primary fails (503, 504 and similar) |
| `LLM_TEMPERATURE` | `0.2` | Low temperature for factual answers |
| `LLM_TIMEOUT_SECONDS` | `120` | Per-request LLM timeout |
| `MCP_TRANSPORT` | `http` | How the **app's client** connects: `http` or `stdio` |
| `MCP_HOST` / `MCP_PORT` | `127.0.0.1` / `8765` | Server bind address. URL = `http://HOST:PORT/mcp` |
| `MCP_AUTOSTART_SERVER` | `true` | The app starts the HTTP server if it isn't running |
| `MAX_AGENT_ITERATIONS` | `6` | Max LLM↔tool rounds per question |
| `LOG_LEVEL` | `INFO` | Root log level |

Settings load through `config/settings.py` (`pydantic-settings`). Secrets are `SecretStr`, so they never show up in `repr()` or logs.

---

## 4. Run

### 4.1 Option A: two terminals (recommended while developing)

```bash
# Terminal 1: MCP server (standalone, any MCP client can connect)
python -m mcp_server --transport http
#   → Uvicorn running on http://127.0.0.1:8765  (endpoint: /mcp)

# Terminal 2: Streamlit UI
streamlit run app.py
#   → http://localhost:8501
```

### 4.2 Option B: one command

```bash
streamlit run app.py
```

With `MCP_AUTOSTART_SERVER=true` (the default), the app checks whether `http://127.0.0.1:8765/mcp` responds. If it doesn't, the app launches `python -m mcp_server --transport http` in the background and waits up to 20 s for it.

### 4.3 Option C: stdio (no port at all)

```bash
MCP_TRANSPORT=stdio streamlit run app.py
```

The MCP client starts the server as a **child process** and talks to it over stdin/stdout.

### 4.4 Server CLI reference

```
python -m mcp_server [--transport stdio|http] [--host HOST] [--port PORT]
```

| Flag | Default | Notes |
|---|---|---|
| `--transport` | `MCP_TRANSPORT` from env (`http`) | `http` = Streamable HTTP via Uvicorn. `stdio` = JSON-RPC on stdin/stdout |
| `--host` | `MCP_HOST` | Use `0.0.0.0` only if you really want it on the LAN (there is no auth) |
| `--port` | `MCP_PORT` | |

In stdio mode, all logs go to **stderr** so they don't corrupt the protocol stream on stdout.

---

## 5. Verify each layer (bottom-up)

Run these in order. Each one checks a layer before you rely on it.

| Step | Command | What success looks like |
|---|---|---|
| 1. Raw TMDB endpoints | `python scripts/test_tmdb_endpoints.py` | `N/N endpoints passed` (your original smoke script) |
| 2. Service layer | `python scripts/smoke_tmdb.py` | `14/14 passed` |
| 3. MCP over stdio | `python scripts/mcp_check.py --transport stdio` | `tools (34)`, 5 resources, 4 prompts, `[OK]` calls plus 2 expected `[ERR]` (structured errors) |
| 4. MCP over HTTP | start server, then `python scripts/mcp_check.py --transport http` | Same output as step 3 |
| 5. Agent | `python scripts/agent_cli.py` | Answers 3 sample queries and lists the MCP tools each one called |
| 6. UI (headless) | `python scripts/ui_check.py` | `[OK]` for all 8 page cases |
| 7. UI + chat (headless) | `python scripts/ui_chat_check.py` | `app.py exceptions: []` plus a real assistant reply |
| 8. Unit tests (offline) | `pytest` | `53 passed` |

### Custom agent queries

```bash
python scripts/agent_cli.py "Movies where Leonardo DiCaprio and Tom Hardy both appear"
python scripts/agent_cli.py --transport stdio "Trending TV shows"
```

Example output:

```
Q: Cast, crew, ratings, genres and trailer for Dune: Part Two
### Dune: Part Two (2024)
* Rating: 8.1 / 10 (9,050+ votes) ...
[intent=details iterations=3]
  - search_movies({'query': 'Dune: Part Two'}) -> success
  - get_movie_details({'movie_id': 693134}) -> success
  - get_movie_credits({'cast_limit': 10, 'movie_id': 693134}) -> success
  - get_movie_videos({'movie_id': 693134}) -> success
```

### MCP Inspector (official GUI client)

```bash
python -m mcp_server --transport http
npx @modelcontextprotocol/inspector
# In the Inspector: Transport = Streamable HTTP, URL = http://127.0.0.1:8765/mcp
```

### Use it from Claude Desktop, Kiro or another MCP host (stdio)

```json
{
  "mcpServers": {
    "moviesvault": {
      "command": "/abs/path/MoviesVault_MCP/.venv/bin/python",
      "args": ["-m", "mcp_server", "--transport", "stdio"],
      "cwd": "/abs/path/MoviesVault_MCP"
    }
  }
}
```

---

## 6. Using the app

| Page | What to do |
|---|---|
| **Home** | Trending, popular, top-rated and trending TV rows; genre shortcuts; a quick "Ask the AI" box |
| **AI Chat** | Type a question or click an example in the sidebar. Expand **"MCP tools used"** to see every call (name, args, status, retried). "New conversation" starts a fresh thread (new memory) |
| **Discover** | Movies or TV; title search or filters (genres, year range, minimum rating, minimum votes, original language, sort); Previous/Next paging |
| **Movie Details** | Open by clicking any poster or by searching. Shows backdrop, poster, stats, cast, key crew, trailers, recommendations, similar titles, reviews and where to watch (US) |
| **People** | Search a person or pick from trending. Biography plus movie and TV credits sortable by popularity, rating or year |
| **Compare** | Two pickers (defaults: Inception vs Interstellar). Side-by-side table with 🏆 markers and overviews |
| **Settings** | MCP status, discovered tools, resources and prompts, a TMDB test button, LLM info, config booleans (never the values), clear cache |

---

## 7. Project layout

```
MoviesVault_MCP/
├── app.py                    # Streamlit entry (st.navigation, warms MCP session)
├── config/                   # settings.py (pydantic-settings), logging.py (redaction)
├── tmdb/                     # service layer: client.py + *_service.py + models.py
├── mcp_server/               # FastMCP server: tools/, resources/, prompts/, server.py, __main__.py
├── mcp_client/               # session manager, sync bridge, autostart, LangChain conversion
├── agent/                    # LangGraph: state, nodes, graph, llm factory, prompts, tools
├── frontend/                 # Streamlit pages + styles + shared components
├── scripts/                  # smoke / verification / CLI scripts
├── tests/                    # offline pytest suite (53 tests)
├── documentation/            # ← you are here
├── requirements.txt / pyproject.toml / README.md / .env.example / .gitignore
```

---

## 8. Stopping and cleaning up

- `Ctrl+C` stops the server or Streamlit.
- If the app auto-started the server, it keeps running in the background after Streamlit exits. Stop it with `pkill -f "mcp_server --transport http"`.
- Clear Streamlit's data cache from the **Settings** page ("Clear UI cache") or with `streamlit cache clear`.
