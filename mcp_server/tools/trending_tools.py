"""Trending tools."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from mcp_server.common import limit_page, run_tool, to_jsonable

Window = Annotated[Literal["day", "week"], Field(description="Trending window: 'day' or 'week'.")]
PageNo = Annotated[int, Field(ge=1, le=500)]
Limit = Annotated[int, Field(ge=1, le=20)]


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def get_trending_movies(time_window: Window = "week", page: PageNo = 1, limit: Limit = 20) -> dict[str, Any]:
        """Trending movies today or this week."""
        async def body(s):
            return limit_page(to_jsonable(await s.trending.movies(time_window, page)), limit)
        return await run_tool("get_trending_movies", body)

    @mcp.tool()
    async def get_trending_tv_shows(time_window: Window = "week", page: PageNo = 1, limit: Limit = 20) -> dict[str, Any]:
        """Trending TV shows today or this week."""
        async def body(s):
            return limit_page(to_jsonable(await s.trending.tv(time_window, page)), limit)
        return await run_tool("get_trending_tv_shows", body)

    @mcp.tool()
    async def get_trending_people(time_window: Window = "week", page: PageNo = 1, limit: Limit = 20) -> dict[str, Any]:
        """Trending people (actors, directors) today or this week."""
        async def body(s):
            return limit_page(to_jsonable(await s.trending.people(time_window, page)), limit)
        return await run_tool("get_trending_people", body)
