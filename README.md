# MoviesVault MCP: Agentic Movie Discovery

**Demo video:** [Watch the demo](https://drive.google.com/file/d/1OXlT-Yetcar2Vdig7mN-GPMYBEViLXyB/view?usp=sharing)

Ask about movies, TV shows and people in natural language. A **LangGraph** agent (Gemini) picks
tools and calls them through a **real MCP client/server connection**. The **FastMCP** server
wraps the **TMDB v3 API** (authenticated with the v4 Bearer read-access token). A dark-themed
**Streamlit** app sits on top.

Full documentation (run guide, tutorial, system design, tech deep dive, problems and decisions,
interview prep, API reference, operations, summary) is in [`documentation/`](documentation/README.md).

## Architecture

```
┌──────────────────────────── Streamlit (app.py, frontend/) ────────────────────────────┐
│  Home · AI Chat · Discover · Movie Details · People · Compare · Settings               │
└───────────────┬──────────────────────────────────────────────┬────────────────────────┘
                │ chat                                         │ all other pages
                ▼                                              ▼
   ┌──────────────────────────┐                   ┌──────────────────────────┐
   │ LangGraph agent (agent/) │  LangChain tools  │ SyncMCPClient            │
   │ process_input → intent → │◄─ via langchain- ─┤ (mcp_client/, background │
   │ plan → select_tools ⇄    │   mcp-adapters    │  event-loop thread)      │
   │ execute_tools → respond  │                   └────────────┬─────────────┘
   └────────────┬─────────────┘                                │
                └──────────────── MCP (Streamable HTTP / stdio) ┘
                                         ▼
                    ┌────────────────────────────────────────┐
                    │ MCP server (mcp_server/, FastMCP)       │
                    │ 34 tools · 5 resources · 4 prompts      │
                    └──────────────────┬─────────────────────┘
                                       ▼
                    ┌────────────────────────────────────────┐
                    │ TMDB service layer (tmdb/)              │
                    │ one TMDBClient.request(): auth, retry,  │
                    │ error mapping, sanitising, TTL cache    │
                    └──────────────────┬─────────────────────┘
                                       ▼
                             api.themoviedb.org/3
```

Streamlit never imports `tmdb/`. Every request goes Streamlit → agent / MCP client → MCP server → TMDB.

## Request flow

### AI chat path

1. The Streamlit chat page (`frontend/chat.py`) sends the user message to the LangGraph agent with a `thread_id`.
2. `process_input` normalises the message. `identify_intent` classifies it with rules (comparison, filmography, similar, discover, and so on). `plan_query` appends the matching planning hint to the system prompt.
3. `select_tools` calls the Gemini model, which is bound to the MCP tools that `langchain-mcp-adapters` loaded from the server. The model returns zero or more tool calls.
4. `execute_tools` runs the calls in parallel through `ToolNode`. Each call is an MCP `tools/call` request over Streamable HTTP (or stdio) to the FastMCP server.
5. The server tool validates arguments, resolves genre names to ids from the cached genre list, and calls the matching service in `tmdb/`.
6. `TMDBClient.request()` is the single outbound path. It adds the Bearer token, retries on 429/5xx/network errors, maps HTTP errors to typed exceptions, sanitises messages, and serves repeat reads from a TTL cache.
7. The tool trims the TMDB payload (id, title, year, rating, truncated overview, genres, image URLs) and returns it. Failures return `{"ok": false, "error": {...}}` instead of raising.
8. Control returns to `select_tools` until the model stops requesting tools or `MAX_AGENT_ITERATIONS` is reached. Then `process_results` and `generate_response` produce the final answer and the list of tool calls shown in the UI.

### Direct page path

Home, Discover, Movie Details, People, Compare and Settings do not use the LLM. They call
`SyncMCPClient`, which runs an async MCP session on a background event-loop thread and exposes
blocking methods to Streamlit. From the server onward the path is the same as above.

### Transport and lifecycle

- `MCP_TRANSPORT=http` connects to `http://127.0.0.1:8765/mcp`. `stdio` spawns the server as a subprocess.
- With `MCP_AUTOSTART_SERVER=true`, the app starts the HTTP server if it is not reachable.
- Conversation state is held by `MemorySaver`, keyed by `thread_id`.

## Setup

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # then fill in your keys
```

| Variable | Purpose |
|---|---|
| `TMDB_API_READ_ACCESS_TOKEN` | TMDB v4 read-access token (used as Bearer) |
| `TMDB_API_KEY` | TMDB v3 key (kept for reference; not sent) |
| `GEMINI_API_KEY` | Google Gemini key |
| `LLM_PROVIDER` / `LLM_MODEL` | `gemini` / `gemini-3.5-flash` (default) |
| `LLM_FALLBACK_MODELS` | Comma list tried when the primary is overloaded |
| `MCP_TRANSPORT` | `http` (default) or `stdio` for the app's MCP client |
| `MCP_HOST` / `MCP_PORT` | Default `127.0.0.1:8765` → `http://127.0.0.1:8765/mcp` |
| `MCP_AUTOSTART_SERVER` | `true`: the app starts the HTTP server if it is not running |
| `MAX_AGENT_ITERATIONS` | Max tool rounds per question (default 6) |
| `TMDB_MAX_RETRIES` | Retries on 429/5xx/network errors (default 6) |

## Run

```bash
# 1) MCP server (standalone; any MCP client can connect)
python -m mcp_server --transport http          # http://127.0.0.1:8765/mcp
python -m mcp_server --transport stdio         # for stdio clients

# 2) Streamlit app (auto-starts the server if MCP_AUTOSTART_SERVER=true)
streamlit run app.py
```

Inspect the server with the MCP Inspector: `npx @modelcontextprotocol/inspector`, then connect
to `http://127.0.0.1:8765/mcp` (Streamable HTTP).

### Verification scripts

```bash
python scripts/smoke_tmdb.py                       # service layer against real TMDB
python scripts/test_tmdb_endpoints.py              # raw endpoint smoke test (original script)
python scripts/mcp_check.py --transport stdio      # tools/resources/prompts over real MCP
python scripts/mcp_check.py --transport http       # same, server must be running
python scripts/agent_cli.py                        # 3 sample agent queries
python scripts/agent_cli.py "Trending TV shows"    # custom query
python scripts/ui_check.py                         # headless render of every page
```

### Tests (no network: sockets are blocked in `tests/conftest.py`)

```bash
pytest
```

## MCP surface

**Tools:** search_movies, get_movie_details, get_popular_movies, get_top_rated_movies,
get_upcoming_movies, get_now_playing_movies, get_movie_credits, get_movie_recommendations,
get_similar_movies, get_movie_videos, get_movie_reviews · search_tv_shows, get_tv_details,
get_popular_tv_shows, get_top_rated_tv_shows, get_airing_today_tv_shows, get_tv_credits,
get_tv_recommendations, get_tv_season_details, get_tv_episode_details · search_people,
get_person_details, get_person_movie_credits, get_person_tv_credits · discover_movies,
discover_tv_shows, get_movie_genres, get_tv_genres · get_trending_movies,
get_trending_tv_shows, get_trending_people · search_multi, get_collection_details,
get_movie_watch_providers.

- Genre filters accept **names** ("Sci-Fi", "Thriller") or ids. The server resolves names from the cached genre list.
- Results are trimmed (id, title, year, rating, vote_count, truncated overview, genres, poster/backdrop URLs). Lists include `page` and `total_pages`.
- Errors never crash the server. They come back as `{"ok": false, "error": {"type", "message"}}`.

**Resources:** `cinemcp://genres/movie`, `cinemcp://genres/tv`, `cinemcp://languages`,
`cinemcp://api/info`, `cinemcp://capabilities`.

**Prompts:** movie_recommendation_prompt, movie_comparison_prompt, movie_research_prompt,
actor_filmography_prompt.

## Agent

`process_input → identify_intent → plan_query → select_tools ⇄ execute_tools → process_results → generate_response`

- Intent is classified by rules (comparison, people_intersection, filmography, similar, discover, …). Each intent adds a planning hint to the system prompt.
- The LLM calls independent tools in parallel through `ToolNode`. Transient failures are retried once, and persistent failures are reported to the LLM and the UI.
- `MAX_AGENT_ITERATIONS` caps tool rounds. At the cap, the agent answers with the data it has.
- `MemorySaver` keeps multi-turn memory per `thread_id`. Bulky tool outputs from earlier turns are dropped from the LLM context.
- The result includes every MCP tool call (name, args, status), and the chat page lists them in the "MCP tools used" section.

## Example queries

- Top 10 sci-fi movies after 2015
- Five highly rated Christopher Nolan movies
- Movies similar to Interstellar
- Movies where Leonardo DiCaprio and Tom Hardy both appear
- Highly rated thrillers from the last five years
- Trending TV shows
- Cast, crew, genres and trailer for Dune: Part Two
- Compare Inception and Interstellar
- Recommend movies: I like mystery and sci-fi

## Troubleshooting

| Symptom | Fix |
|---|---|
| `TMDBServerError: Network error … (ConnectError)` / connection resets | Some ISPs block or reset TLS to `api.themoviedb.org` (common in India). The client retries quickly, but if resets persist, use a VPN or another DNS server (1.1.1.1 / 8.8.8.8). `curl -I https://api.themoviedb.org/3` should connect. |
| `TMDBAuthError` | Check `TMDB_API_READ_ACCESS_TOKEN`. It must be the long v4 token, not the v3 key. |
| "AI model is busy (503)" / 504 | Gemini is overloaded. Set `LLM_FALLBACK_MODELS` or change `LLM_MODEL`. |
| `404 … model no longer available` | Pick a model your key can use and set it as `LLM_MODEL`. |
| App says the MCP server is not reachable | Start `python -m mcp_server --transport http` or set `MCP_AUTOSTART_SERVER=true`. Make sure port 8765 is free. |
| `Error in standalone SSE writer … ClosedResourceError` in server log | Benign MCP SDK message logged when a client disconnects. |

## Security

- Secrets are `SecretStr` in `config/settings.py` and are only read inside the TMDB client and the LLM factory.
- A logging filter redacts Bearer tokens, Google keys, JWTs and `key=`/`token=` params. httpx URL logging is silenced.
- TMDB error messages are sanitised. The Settings page shows only booleans.

*This product uses the TMDB API but is not endorsed or certified by TMDB.*
