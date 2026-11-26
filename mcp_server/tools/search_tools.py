"""Cross-type search tools."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from mcp_server.common import limit_page, run_tool, to_jsonable


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def search_multi(
        query: Annotated[str, Field(min_length=1, max_length=200)],
        page: Annotated[int, Field(ge=1, le=500)] = 1,
        limit: Annotated[int, Field(ge=1, le=20)] = 10,
    ) -> dict[str, Any]:
        """Search movies, TV shows and people at once (each result has media_type)."""
        async def body(s):
            return limit_page(to_jsonable(await s.search.multi(query, page)), limit)
        return await run_tool("search_multi", body)
