"""TV tools."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from mcp_server.common import limit_page, run_tool, to_jsonable

TvId = Annotated[int, Field(gt=0, description="TMDB TV show id (use search_tv_shows to find it).")]
PageNo = Annotated[int, Field(ge=1, le=500)]
Limit = Annotated[int, Field(ge=1, le=20, description="Max items to return.")]


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def search_tv_shows(
        query: Annotated[str, Field(min_length=1, max_length=200, description="TV show name.")],
        first_air_date_year: Annotated[int | None, Field(ge=1900, le=2100)] = None,
        page: PageNo = 1,
        limit: Limit = 10,
    ) -> dict[str, Any]:
        """Search TV shows by name."""
        async def body(s):
            return limit_page(to_jsonable(await s.search.tv(query, page, first_air_date_year)), limit)
        return await run_tool("search_tv_shows", body)

    @mcp.tool()
    async def get_tv_details(tv_id: TvId) -> dict[str, Any]:
        """Full TV show details: seasons, episode counts, creators, top cast, genres, rating, trailer."""
        return await run_tool("get_tv_details", lambda s: s.tv.details(tv_id))

    @mcp.tool()
    async def get_popular_tv_shows(page: PageNo = 1, limit: Limit = 20) -> dict[str, Any]:
        """Currently popular TV shows."""
        async def body(s):
            return limit_page(to_jsonable(await s.tv.popular(page)), limit)
        return await run_tool("get_popular_tv_shows", body)

    @mcp.tool()
    async def get_top_rated_tv_shows(page: PageNo = 1, limit: Limit = 20) -> dict[str, Any]:
        """All-time top rated TV shows."""
        async def body(s):
            return limit_page(to_jsonable(await s.tv.top_rated(page)), limit)
        return await run_tool("get_top_rated_tv_shows", body)

    @mcp.tool()
    async def get_airing_today_tv_shows(page: PageNo = 1, limit: Limit = 20) -> dict[str, Any]:
        """TV shows with an episode airing today."""
        async def body(s):
            return limit_page(to_jsonable(await s.tv.airing_today(page)), limit)
        return await run_tool("get_airing_today_tv_shows", body)

    @mcp.tool()
    async def get_tv_credits(tv_id: TvId, cast_limit: Annotated[int, Field(ge=1, le=50)] = 15) -> dict[str, Any]:
        """Cast and key crew of a TV show."""
        return await run_tool("get_tv_credits", lambda s: s.tv.credits_for(tv_id, cast_limit))

    @mcp.tool()
    async def get_tv_recommendations(tv_id: TvId, page: PageNo = 1, limit: Limit = 10) -> dict[str, Any]:
        """Recommended TV shows based on a show."""
        async def body(s):
            return limit_page(to_jsonable(await s.tv.recommendations(tv_id, page)), limit)
        return await run_tool("get_tv_recommendations", body)

    @mcp.tool()
    async def get_tv_season_details(
        tv_id: TvId, season_number: Annotated[int, Field(ge=0, le=200)]
    ) -> dict[str, Any]:
        """Episodes of one season (number, name, air date, runtime, rating)."""
        return await run_tool("get_tv_season_details", lambda s: s.tv.season(tv_id, season_number))

    @mcp.tool()
    async def get_tv_episode_details(
        tv_id: TvId,
        season_number: Annotated[int, Field(ge=0, le=200)],
        episode_number: Annotated[int, Field(ge=1, le=5000)],
    ) -> dict[str, Any]:
        """Details of a single episode, including guest stars."""
        return await run_tool(
            "get_tv_episode_details", lambda s: s.tv.episode(tv_id, season_number, episode_number)
        )
