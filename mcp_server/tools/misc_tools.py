"""Extra tools: collections and watch providers."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from mcp_server.common import run_tool


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def get_collection_details(
        collection_id: Annotated[int, Field(gt=0, description="TMDB collection id (from get_movie_details.collection).")],
    ) -> dict[str, Any]:
        """All movies in a franchise collection, ordered by release date."""
        return await run_tool("get_collection_details", lambda s: s.misc.collection(collection_id))

    @mcp.tool()
    async def get_movie_watch_providers(
        movie_id: Annotated[int, Field(gt=0)],
        region: Annotated[str | None, Field(description="ISO 3166-1 code, e.g. 'US'. Omit for all regions (large).")] = "US",
    ) -> dict[str, Any]:
        """Where to stream / rent / buy a movie (data by JustWatch)."""
        return await run_tool(
            "get_movie_watch_providers", lambda s: s.misc.movie_watch_providers(movie_id, region)
        )
