"""Discover + genre tools."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from mcp_server.common import limit_page, run_tool, to_jsonable
from tmdb import DiscoverFilters

Limit = Annotated[int, Field(ge=1, le=20, description="Max items to return.")]


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def discover_movies(filters: DiscoverFilters, limit: Limit = 20) -> dict[str, Any]:
        """Filter movies by genre NAMES (e.g. ['Science Fiction'] or ['Sci-Fi']), year/year range,
        minimum rating & votes, language, runtime, certification, watch providers and people
        (with_cast=[id1,id2] returns films where BOTH appear).
        sort_by: popularity.desc | vote_average.desc | vote_count.desc | primary_release_date.desc | revenue.desc.
        Tip: when sorting by vote_average, set min_votes (e.g. 300) to avoid obscure titles."""
        async def body(s):
            return limit_page(to_jsonable(await s.discover.movies(filters)), limit)
        return await run_tool("discover_movies", body)

    @mcp.tool()
    async def discover_tv_shows(filters: DiscoverFilters, limit: Limit = 20) -> dict[str, Any]:
        """Filter TV shows by genre names, first-air year/range, rating, votes, language, runtime.
        sort_by: popularity.desc | vote_average.desc | vote_count.desc | first_air_date.desc.
        (with_cast/with_people/certification are ignored for TV.)"""
        async def body(s):
            return limit_page(to_jsonable(await s.discover.tv(filters)), limit)
        return await run_tool("discover_tv_shows", body)

    @mcp.tool()
    async def get_movie_genres() -> dict[str, Any]:
        """List of official TMDB movie genres (id + name)."""
        async def body(s):
            return {"genres": await s.misc.genres("movie")}
        return await run_tool("get_movie_genres", body)

    @mcp.tool()
    async def get_tv_genres() -> dict[str, Any]:
        """List of official TMDB TV genres (id + name)."""
        async def body(s):
            return {"genres": await s.misc.genres("tv")}
        return await run_tool("get_tv_genres", body)
