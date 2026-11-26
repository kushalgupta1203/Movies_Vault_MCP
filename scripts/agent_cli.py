"""Run the LangGraph agent from the command line.

    python scripts/agent_cli.py                      # runs the 3 built-in sample queries
    python scripts/agent_cli.py "Trending TV shows"  # one custom query
    python scripts/agent_cli.py --transport stdio ...
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent import MovieAgent  # noqa: E402
from mcp_client import MCPClientManager  # noqa: E402

SAMPLES = [
    "Top 10 sci-fi movies after 2015",
    "Movies where Leonardo DiCaprio and Tom Hardy both appear",
    "Compare Inception and Interstellar",
]


async def main(queries: list[str], transport: str | None) -> int:
    manager = MCPClientManager(transport)  # type: ignore[arg-type]
    agent = MovieAgent(manager)
    thread = str(uuid.uuid4())
    for q in queries:
        print("=" * 80, f"\nQ: {q}\n")
        res = await agent.ainvoke(q, thread)
        print(res.response, "\n")
        print(f"[intent={res.intent} iterations={res.iterations}]")
        for tc in res.tool_calls:
            flag = " (retried)" if tc["retried"] else ""
            print(f"  - {tc['name']}({tc['args']}) -> {tc['status']}{flag}")
        if res.errors:
            print("  errors:", res.errors)
    await manager.close()
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("queries", nargs="*")
    p.add_argument("--transport", choices=["stdio", "http"], default=None)
    a = p.parse_args()
    sys.exit(asyncio.run(main(a.queries or SAMPLES, a.transport)))
