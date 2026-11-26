"""Verify the MCP server over a real client connection.

    python scripts/mcp_check.py --transport stdio
    python scripts/mcp_check.py --transport http     # server must be running
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_client import MCPClientManager  # noqa: E402

CALLS: list[tuple[str, dict]] = [
    ("search_movies", {"query": "Interstellar", "limit": 2}),
    ("get_movie_details", {"movie_id": 157336}),
    ("discover_movies", {"filters": {"genres": ["Sci-Fi"], "year_from": 2016,
                                     "sort_by": "vote_average.desc", "min_votes": 1000}, "limit": 3}),
    ("search_people", {"query": "Christopher Nolan", "limit": 1}),
    ("get_person_movie_credits", {"person_id": 525, "role": "crew", "department": "Directing",
                                  "sort_by": "rating", "limit": 5}),
    ("get_trending_tv_shows", {"limit": 3}),
    ("get_movie_details", {"movie_id": 999999999}),  # expect structured TMDBNotFound
    ("discover_movies", {"filters": {"genres": ["NotAGenre"]}}),  # expect InvalidInput
]


async def main(transport: str) -> int:
    m = MCPClientManager(transport)  # type: ignore[arg-type]
    await m.connect()
    print(f"tools ({len(m.tools)}):", ", ".join(sorted(t.name for t in m.tools)))
    print("resources:", await m.list_resources())
    print("prompts:", await m.list_prompts())
    print("genres resource sample:", (await m.read_resource("cinemcp://genres/movie"))[:3])
    for name, args in CALLS:
        r = await m.call_tool(name, args)
        if r.get("ok"):
            res = r.get("results")
            summary = ([x.get("title") or x.get("name") for x in res] if isinstance(res, list)
                       else r.get("title") or [c.get("title") for c in r.get("crew", [])])
            print(f"[OK]  {name}: page={r.get('page')} total_pages={r.get('total_pages')} -> {summary}")
        else:
            print(f"[ERR] {name}: {r['error']}")
    lc = await m.langchain_tools()
    print("langchain tools:", len(lc), "| sample schema keys:",
          list(lc[0].args_schema["properties"]) if isinstance(lc[0].args_schema, dict) else "?")
    await m.close()
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    sys.exit(asyncio.run(main(p.parse_args().transport)))
