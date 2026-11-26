# 06 · Interview Prep: MoviesVault MCP

The questions are grouped by topic. Each answer is written so you can say it out loud and point to this project. **★** marks the questions that come up most often.

---

## Section 1: Project walkthrough

**Q1 ★ Describe the project in two minutes.**
MoviesVault is an agentic movie-discovery app. A user asks something like "movies where DiCaprio and Tom Hardy both appear". A LangGraph agent running on Gemini decides which tools to call. It calls them over a real MCP connection to a FastMCP server, which wraps TMDB through a typed async service layer. The server exposes 34 tools, 5 resources and 4 prompts over stdio or Streamable HTTP, so any MCP client can use it. The Streamlit frontend has a chat page that shows every MCP tool call, plus browse pages that also go through MCP. Streamlit never talks to TMDB. I focused on resilience (retries, fallbacks, structured errors), small LLM context (trimmed payloads) and testability (53 offline tests, including real MCP sessions in memory).

**Q2 ★ Why MCP at all? Why not call the TMDB functions directly from the agent?**
Three reasons. Reuse: the same server works with Claude Desktop, the MCP Inspector, Kiro or any other agent without changes. Separation: reasoning and UI live in one process, while data access and secrets live in another. The TMDB token never leaves the server. Standardisation: tool schemas, discovery and errors follow a protocol instead of ad-hoc glue. The cost is one more process and some serialisation, which is small next to TMDB and LLM latency.

**Q3 What was the hardest part?**
Two things. The network: about 75% of TLS connections to TMDB were being reset on the network path. I proved it wasn't my code with raw socket and SNI probes, then tuned the retry policy and used connection reuse. And concurrency: making Streamlit's synchronous rerun model work with async, anyio-based MCP sessions. I solved that with a single background event loop and an owner task for the session.

**Q4 How do you know it works?**
Bottom-up checks: a real-network smoke test of the service layer (14/14), an MCP check over both transports, an agent CLI with the sample queries (two-actor, comparison, filmography and others), headless Streamlit AppTest renders of every page plus a real chat turn, and 53 offline pytest tests with sockets blocked.

---

## Section 2: Model Context Protocol

**Q5 ★ What is MCP and what are its main primitives?**
An open JSON-RPC 2.0 protocol that connects LLM hosts to external capabilities. The server primitives are **tools** (model-controlled functions with JSON Schema input), **resources** (application-controlled, read-only data by URI) and **prompts** (user-controlled templates). Clients can offer sampling, elicitation and roots back to servers.

**Q6 ★ Compare the stdio and Streamable HTTP transports.**
stdio: the client spawns the server as a child process and exchanges newline-delimited JSON-RPC on stdin/stdout. It is simple, local, has no port and is 1:1, and stdout must stay clean. Streamable HTTP: one endpoint. The client POSTs messages, and the server answers with JSON or an SSE stream. An optional GET opens a server-push stream, and sessions use the `Mcp-Session-Id` header. It works for remote, shared, multi-client servers. I default to HTTP so the server runs independently and survives UI reloads.

**Q7 Describe the MCP lifecycle.**
`initialize` (protocol version, capabilities, client and server info) → `notifications/initialized` → operations such as `tools/list` (paginated with `nextCursor`), `tools/call`, `resources/read`, `prompts/get` → shutdown, which is a DELETE of the session for HTTP or closing the streams for stdio.

**Q8 Tools vs resources: when do you use which?**
A tool is an action or query that the model decides to run, often with parameters and side effects. A resource is context the application chooses to load. I made genres, languages and capabilities resources because they are static reference data. Genres are *also* exposed as tools because the LLM can't read resources by itself in this setup.

**Q9 ★ How do you handle errors in MCP tools?**
Every tool body runs inside `run_tool()`, which catches typed TMDB errors, validation errors and anything unexpected, and returns `{"ok": false, "error": {"type", "message"}}` with the message redacted. The server never crashes, the LLM can read the error and fix its call (an invalid genre comes back with the list of valid ones), and the agent can retry transient types. Schema violations are still rejected by FastMCP with `isError`.

**Q10 How does FastMCP produce the tool schema?**
It inspects the function signature. `Annotated[int, Field(ge=1, le=500, description=…)]` and Pydantic models become JSON Schema properties and constraints, and the docstring becomes the description. Arguments are validated before the function runs.

**Q11 How would you secure an MCP server for remote use?**
Bind to localhost by default; for remote use, add an auth layer (FastMCP's token verifier or OAuth support, or a gateway with API keys or mTLS), use TLS, validate the Origin header and set transport security, rate-limit per client, follow least privilege (this server is read-only), keep secrets on the server, and redact logs.

**Q12 Why are tool descriptions so important?**
They are the only documentation the LLM gets. Mine say when to use each tool and include tips. `get_person_movie_credits` explains `role='crew', department='Directing'` for directors and how to intersect two actors. `discover_movies` suggests `min_votes` when sorting by rating.

---

## Section 3: LangGraph and agents

**Q13 ★ Explain your graph.**
`process_input → identify_intent → plan_query → select_tools`. If the LLM returned tool calls, go to `execute_tools → process_results →` back to `select_tools`. Otherwise go to `generate_response → END`. An empty query goes straight to `generate_response`.

**Q14 ★ How do you stop infinite loops?**
`iteration_count` goes up on every LLM round. When it reaches `MAX_AGENT_ITERATIONS`, `select_tools` calls the model **without tools** and with a "budget exhausted, answer now" instruction, and adds a note to `errors`. `recursion_limit=60` is a hard backstop. A test checks that the limit stops the loop and still produces an answer.

**Q15 What are reducers and why did you write a custom one?**
A reducer defines how a node's partial update merges into state. `messages` uses `add_messages` (append, or replace by id). For `tool_calls`, `tool_results` and `errors` I wrote `accumulate`: append, but `None` resets the list. That lets `process_input` clear the per-turn lists while conversation memory persists through the checkpointer.

**Q16 ★ How does multi-turn memory work?**
The graph is compiled with `MemorySaver`. Each invoke passes `{"configurable": {"thread_id": …}}`, and the checkpointer restores that thread's state. The UI keeps one `thread_id` per chat session in `st.session_state`, and "New conversation" changes it. The agent state is separate from the UI's display history.

**Q17 How do you keep the context window under control across turns?**
Tool payloads are trimmed on the server. `limit` parameters cap list sizes. `_trim_history` drops earlier turns' tool calls and ToolMessages, keeping only human and final AI text (up to 40 messages), and it never separates a tool call from its result.

**Q18 How are parallel tool calls executed?**
Gemini can return several function calls in one message. `ToolNode` runs every call in the last AIMessage concurrently and returns one ToolMessage per `tool_call_id`. For the two-actor query, both `search_people` calls run at once.

**Q19 ★ Walk through the "both DiCaprio and Hardy" case.**
Intent is `people_intersection`, and the plan hint says to resolve both people, then use `discover_movies` with `with_cast=[a,b]` or intersect their credits. Round 1: two parallel `search_people` calls → ids 6193 and 2524. Round 2: `discover_movies(with_cast=[6193,2524])` plus both `get_person_movie_credits(role='cast')`. Round 3: the answer, Inception and The Revenant. TMDB's comma syntax in `with_cast` means AND, and the credits intersection cross-checks it.

**Q20 Why rule-based intent instead of an LLM classifier?**
No extra latency or cost, deterministic, and unit-testable. The intent only adds a hint to the system prompt; the main LLM still sees every tool. A wrong guess means a slightly less specific hint, not a wrong answer.

**Q21 How does tool failure handling work in the agent?**
After `ToolNode` runs, I parse each result. If the ToolMessage status is error, or the payload's error type is transient (`TMDBServerError`, `TMDBRateLimited`, `ConnectionError`, `InternalError`), I re-run that single call once. Every call is recorded with `status`, `error` and `retried`. If it still fails, the LLM sees the error and explains it, and the UI shows ⚠️.

**Q22 Why not `create_react_agent`?**
The spec wanted explicit intent and planning nodes, typed bookkeeping, a retry policy and forced-answer behaviour. A custom graph makes those visible and testable. For a simpler project the prebuilt agent would be fine.

**Q23 How did you test the graph without an LLM?**
With `ScriptedLLM`, a `BaseChatModel` subclass that returns scripted AIMessages (including tool calls) and records the messages it received. Fake `StructuredTool`s count calls and can fail N times. Tests cover a direct answer, parallel calls, the iteration limit, retry-then-success, persistent failure, memory with per-turn reset, thread isolation, and intent classification.

---

## Section 4: LangChain and LLM integration

**Q24 How do MCP tools become LangChain tools?**
`langchain-mcp-adapters.convert_mcp_tool_to_langchain_tool` creates a `StructuredTool` that keeps the MCP name, description and inputSchema. Its coroutine calls `session.call_tool`, the response format is content plus artifact (structured content goes into `ToolMessage.artifact`), and `isError` becomes a ToolMessage with error status instead of an exception.

**Q25 Why pass a proxy instead of the real session?**
Tools keep a reference to the session. After a reconnect, the real session object is dead. My `_SessionProxy.call_tool` forwards to the manager, which reconnects and retries, so tools stay valid for the life of the process.

**Q26 ★ How is the LLM provider abstracted?**
`agent/llm.py` has a `_PROVIDERS` registry mapping a name to `factory(settings, model)`. `get_chat_models()` builds the primary model plus fallbacks from env, and `with_tools_and_fallbacks()` binds tools to each and chains them with `with_fallbacks`. Adding OpenAI means adding one factory. The MCP code never knows which LLM is in use.

**Q27 How do you handle LLM outages?**
Per-model `max_retries=1`, then fallback models (`LLM_FALLBACK_MODELS`), a configurable timeout, and `friendly_error()` mapping 503, 504 and 429 to readable messages. During testing, a fallback model answered when the primary returned 503.

**Q28 How do you reduce hallucination?**
Ground answers in tools: the system prompt forbids invented titles, ratings, numbers or ids. Payloads contain the facts users ask about (rating, votes, year, genres, directors, cast, trailer). Temperature is low (0.2). Prompts tell the model to say so when the tools return nothing. I tightened the prompt after a comparison answer added composer and theme details that no tool had returned.

---

## Section 5: Python async and concurrency

**Q29 ★ How do you call async code from Streamlit?**
With a process-wide `AsyncRunner`: one event loop on a daemon thread, and `asyncio.run_coroutine_threadsafe(coro, loop).result(timeout)` from the Streamlit thread. It is cached as a singleton. It's not `asyncio.run()` per rerun, because that creates a new loop each time and breaks loop-bound objects like the MCP session.

**Q30 What is the anyio cancel-scope error and how did it affect you?**
anyio's structured concurrency requires a task group or cancel scope to be exited by the task that entered it. The MCP transports use them. In production I open and close the session inside a dedicated owner task that waits on a stop event. In tests, pytest-asyncio async fixtures tear down in a different task, so I open the session inside each test with an async context-manager factory.

**Q31 Why `asyncio.Lock` with double-checked initialisation in the server?**
Several concurrent tool calls could race to create `TMDBServices`. The lock plus a re-check ensures exactly one client and connection pool. The first check outside the lock keeps the fast path lock-free.

**Q32 Could the AsyncRunner deadlock?**
Yes, if `run()` were called from the loop's own thread, because it would block waiting on itself. It checks for that and raises. Every call also has a timeout so the UI never hangs forever.

**Q33 Threads vs asyncio here: why both?**
Streamlit is thread-based and synchronous. MCP, httpx and LangGraph I/O are asyncio. One loop thread isolates all async I/O, and the async code inside it is concurrent (parallel tool calls, a shared connection pool).

---

## Section 6: HTTP resilience and API design

**Q34 ★ Describe your retry strategy.**
Retry only what is retryable: 429, 500, 502, 503, 504 and transport errors. 4xx errors like 401 and 404 fail immediately with typed errors. Backoff is `min(0.5·2^n, 8s)` plus jitter. On 429, honor `Retry-After` (seconds or HTTP-date, capped at 30 s). Transport resets get a short linear delay because they are random rather than load-related. Retries default to 6.

**Q35 Why jitter?**
To avoid synchronised retry storms ("thundering herd") when many clients fail at the same moment.

**Q36 Why one shared `AsyncClient`?**
Connection pooling and keep-alive: fewer TCP and TLS handshakes, lower latency, and on our network, fewer chances to hit a reset. Auth headers and timeouts are configured in one place.

**Q37 How do you prevent secrets from leaking through errors?**
`TMDBError` redacts its message in the constructor. Error payloads redact again. The root log filter redacts messages and traceback text (Bearer tokens, AIza keys, JWT shapes, `key=` and `token=` params). httpx URL logging is silenced, settings use `SecretStr`, and the UI shows only booleans. A test checks that a token echoed back in an error body doesn't appear in the exception.

**Q38 Why `append_to_response`?**
Details, credits and videos come back in one request instead of three. That means less latency and less rate-limit pressure.

**Q39 How does pagination work in your API?**
Every list returns `page`, `total_pages` (capped at 500, TMDB's maximum) and `total_results`. Tools accept `page` (1–500) and `limit` (1–20) so the LLM can fetch small slices. The Discover page has Previous/Next buttons driven by `total_pages`.

**Q40 Why accept genre names?**
LLMs often guess ids wrong. The server resolves names through a cached genre list plus aliases (sci-fi → Science Fiction; TV sci-fi → "Sci-Fi & Fantasy"), and unknown names return the valid options. The model doesn't need to know TMDB ids.

---

## Section 7: Data modelling and Pydantic

**Q41 Why trim TMDB payloads?**
Raw objects are large and noisy. A summary of about 12 fields with a 280-character overview and genre names cuts tokens and cost, speeds up responses, and leaves less room for the model to misread. Details tools give depth when it's needed.

**Q42 How is `DiscoverFilters` validated?**
Field constraints (years 1870–2100, rating 0–10, page 1–500), a `model_validator` for `year_from ≤ year_to` and `min_runtime ≤ max_runtime`, and service-level checks of `sort_by` against an allow-list. Errors become `InvalidInput`.

**Q43 What does `SecretStr` give you?**
`repr` and `str` show `**********`, so a secret logged or printed by accident is masked. You have to call `.get_secret_value()` on purpose, and I do that in exactly two places.

---

## Section 8: Streamlit

**Q44 ★ `cache_resource` vs `cache_data`?**
`cache_resource` stores one shared, uncopied object, for things like connections, clients and the agent. `cache_data` memoises serialisable results by their arguments and returns copies, with an optional TTL. I use it for tool results (10 min), with JSON-serialised args as the key, and I clear it when a result has `ok=false` so failures aren't cached.

**Q45 How do you keep agent memory separate from `st.session_state`?**
`session_state` holds only the display history and the `thread_id`. The real conversation state lives in LangGraph's checkpointer, keyed by that id.

**Q46 How did you make posters clickable?**
I render the grid myself as HTML `<a>` cards linking to `movie_details?id=…&type=…` or `people?id=…`. The pages read `st.query_params`. All text is `html.escape`d to prevent XSS from TMDB content.

**Q47 How did you test Streamlit pages?**
With `streamlit.testing.v1.AppTest`: each page is rendered headlessly with query params, and I assert there are no exceptions. A separate script runs `app.py` itself and sets a real chat input.

---

## Section 9: Testing

**Q48 ★ How do you guarantee tests don't hit the network?**
An autouse fixture patches `socket.connect` (for IPv4 and IPv6) and `getaddrinfo` to raise. All HTTP goes through `httpx.MockTransport` or respx. The MCP tests use in-memory streams. Any accidental network call fails loudly.

**Q49 Describe the test pyramid.**
Unit: the client (auth header, param cleaning, error mapping, retries, `Retry-After`, invalid JSON, redaction) and the services (mapping, genre resolution, caching, discover params, credits merge). Integration: a real MCP client and server in memory testing registration, resources, prompts, payload shape, structured errors and validation. Behaviour: the agent graph with a scripted LLM. Real-network and UI checks live in scripts so CI stays deterministic.

**Q50 How do you test retries without waiting?**
`backoff_base=0` is injected, plus `Retry-After: 0`, and assertions check the route call counts. For example, 503 is called 3 times with `TMDB_MAX_RETRIES=2`, and 404 is called once.

---

## Section 10: System design follow-ups

**Q51 ★ How would you scale to 10k users?**
Run the MCP server as a separate horizontally scaled service, using stateless HTTP mode or sticky sessions on `Mcp-Session-Id`. Use Redis for the TMDB cache and response caching, and a Postgres checkpointer for memory. Add a token-bucket rate limiter for TMDB (about 40 rps) and a request-coalescing layer for hot keys like trending. Put the UI behind a load balancer, stream LLM output, add queueing and backpressure for LLM calls, and add observability (LangSmith or OpenTelemetry traces, metrics on tool latency and error rate).

**Q52 TMDB rate-limits you in production. What do you do?**
Honor `Retry-After` (already done), add client-side token-bucket limiting, cache aggressively (trending changes daily, details rarely), coalesce identical in-flight requests, and pre-warm popular lists.

**Q53 How would you add a second data source (for example OMDb or IMDb ratings)?**
Add a new service module and tools, or a separate MCP server. The agent can bind tools from several servers, which is a natural use of MCP composition. Prefix tool names to avoid collisions.

**Q54 How would you persist chat history?**
Use `SqliteSaver` or `PostgresSaver` instead of `MemorySaver`, with the thread id tied to a user id, and add a retention policy.

**Q55 How would you stream responses?**
Use `graph.astream_events` or `stream_mode="messages"` on the background loop, push chunks through a queue to the Streamlit thread, and render them with `st.write_stream`. Tool calls can be shown live as they start and finish.

**Q56 How would you evaluate answer quality?**
Build a golden set of queries with expected tool sequences and facts (for example DiCaprio+Hardy → {Inception, The Revenant}). Assert the tool trajectory and facts, use LLM-as-judge for helpfulness, track latency, token use and tool-error rate, and run it in CI against recorded cassettes.

**Q57 What are the risks of giving an LLM tools?**
Prompt injection through tool output, runaway loops, cost blowups, wrong arguments, and data exfiltration for tools with side effects. Mitigations here: read-only tools, validated and bounded inputs, iteration and recursion caps, trimmed outputs, secrets kept on the server, redaction, and treating tool output as data.

---

## Section 11: Behavioural and decision questions

**Q58 Tell me about a bug you debugged.**
The director filmography bug. "Nolan's best directed films" came back as *Odyssey, Oppenheimer, Insomnia*. I reproduced it with a small script against the service layer and found the crew de-duplication merged jobs but kept only the first department, so the Directing filter missed the films where his first listed department was Writing. I fixed the merge and added two regression tests.

**Q59 Tell me about a time you had to separate an environment problem from a code problem.**
The TMDB connection resets. Before touching code I compared hosts, probed each IP with raw TLS sockets, varied ALPN, TLS version and SNI, and showed resets happened only on the path to TMDB. Then I changed only what was within my control: the retry policy for transport errors, connection reuse, configurable retries and documentation.

**Q60 Name a trade-off you made deliberately.**
Routing even the browse pages through MCP. It adds a dependency on the server, but it gives one data path, one security boundary and one thing to test, and it enforces the rule that the UI never touches TMDB. Autostart and clear errors reduce the cost.

**Q61 What would you do differently or next?**
Streaming answers, a persistent checkpointer, auth on the HTTP endpoint, a TMDB rate limiter, eval suites with recorded fixtures, OpenTelemetry tracing, and output schemas (`outputSchema`) on every tool for strict typing.

**Q62 How did you stay within the spec?**
I kept a checklist from the spec (folder structure, the tool list, the hard rules, acceptance criteria) and checked each phase before moving on: smoke test, MCP check on both transports, agent CLI with the required cases, UI render checks, offline tests. I also documented where I deviated, for example the mcp version pin and the default model, and why.

---

## Section 12: Rapid-fire

| Q | A |
|---|---|
| JSON-RPC version? | 2.0 |
| Default MCP HTTP path? | `/mcp` |
| How many tools? | 34 (plus 5 resources and 4 prompts) |
| Where do server logs go in stdio mode? | stderr |
| TMDB auth used? | v4 read-access token as `Authorization: Bearer` |
| TMDB page cap? | 500 |
| Comma vs pipe in `with_genres`? | comma = AND, pipe = OR |
| Checkpointer? | `MemorySaver`, keyed by `thread_id` |
| Agent iteration cap? | `MAX_AGENT_ITERATIONS`, default 6 |
| UI cache TTL? | 600 s; static TMDB data cached for 1 h on the server |
| How are secrets typed? | `pydantic.SecretStr` |
| What does `GET /mcp 406` mean in the logs? | the liveness probe; expected |
| Why is Gemini's content a list? | content blocks; use `.text` |
| What runs FastMCP over HTTP? | Uvicorn (Starlette app) |
| Retryable statuses? | 429, 500, 502, 503, 504 plus transport errors |
| Test count? | 53, offline |
