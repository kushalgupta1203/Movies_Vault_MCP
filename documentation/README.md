# MoviesVault MCP: Documentation

This folder holds the long-form documentation for **MoviesVault MCP**. The app takes movie, TV and people questions in natural language and answers them with a LangGraph agent. The agent reaches TMDB (The Movie Database) through a real MCP (Model Context Protocol) server.

## Reading order

| # | Document | What it covers | Read it when |
|---|---|---|---|
| 01 | [Getting Started](01_GETTING_STARTED.md) | Install, configure, run the server and app, verification scripts, every command | First, to get it running |
| 02 | [Tutorial: How It Works](02_TUTORIAL_HOW_IT_WORKS.md) | One query followed end to end, layer by layer, with the code involved | You want to understand the flow |
| 03 | [System Design & Architecture](03_SYSTEM_DESIGN_AND_ARCHITECTURE.md) | Components, data flow, diagrams, contracts, concurrency model, failure handling, scaling | You want the big picture or plan to extend it |
| 04 | [Tech Stack Deep Dive](04_TECH_STACK_DEEP_DIVE.md) | Each library and protocol: what it is, how it works, how this project uses it | You want to learn the technologies |
| 05 | [Problems Faced & Decisions](05_PROBLEMS_AND_DECISIONS.md) | Real problems from the build (root cause and fix) and design decisions with trade-offs | Design reviews and interviews |
| 06 | [Interview Prep](06_INTERVIEW_PREP.md) | 70+ questions with model answers, from basics to system design | Interview preparation |
| 07 | [MCP API Reference](07_MCP_API_REFERENCE.md) | Every tool, resource and prompt, with parameters and example payloads | Calling the server from any MCP client |
| 08 | [Testing, Operations & Troubleshooting](08_TESTING_OPERATIONS_TROUBLESHOOTING.md) | Test strategy, offline guarantees, logs, security, common errors | Debugging, CI and running it day to day |
| 09 | [Project Summary](09_PROJECT_SUMMARY.md) | One-page overview, numbers, resume bullets, elevator pitch | Quick recap or portfolio use |
| -- | [Quick Reference](QUICK_REFERENCE.txt) | Plain-text cheat sheet of commands and settings | Keep it open in a terminal |

## The project in one paragraph

A Streamlit UI sends user questions to a **LangGraph agent** that runs on Google **Gemini**. The agent finds its tools at runtime from a **FastMCP server** over **Streamable HTTP** (or stdio), using `langchain-mcp-adapters`. The server exposes 34 tools, 5 resources and 4 prompts. They wrap a typed, async **TMDB service layer** built on a single `httpx` request method that handles Bearer authentication, retry with backoff, `Retry-After`, typed errors, secret redaction and TTL caching. The non-chat pages also get their data through the same MCP client, so **Streamlit never calls TMDB directly**.

```
Streamlit ──► LangGraph agent / MCP client ──► MCP server ──► TMDB service layer ──► TMDB API
```
