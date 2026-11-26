"""MCP resources: genres, languages, API info, capabilities."""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from mcp_server.common import get_services, to_jsonable

APP_NAME = "MoviesVault MCP"


def register_all(mcp: FastMCP) -> None:
    @mcp.resource("cinemcp://genres/movie", name="movie_genres", mime_type="application/json",
                  description="Official TMDB movie genres (id, name).")
    async def movie_genres() -> str:
        s = await get_services()
        return json.dumps(to_jsonable(await s.misc.genres("movie")))

    @mcp.resource("cinemcp://genres/tv", name="tv_genres", mime_type="application/json",
                  description="Official TMDB TV genres (id, name).")
    async def tv_genres() -> str:
        s = await get_services()
        return json.dumps(to_jsonable(await s.misc.genres("tv")))

    @mcp.resource("cinemcp://languages", name="languages", mime_type="application/json",
                  description="ISO 639-1 languages supported by TMDB.")
    async def languages() -> str:
        s = await get_services()
        langs = await s.misc.languages()
        return json.dumps([{"code": l["iso_639_1"], "name": l.get("english_name")} for l in langs])

    @mcp.resource("cinemcp://api/info", name="api_info", mime_type="application/json",
                  description="TMDB API information and attribution.")
    def api_info() -> str:
        return json.dumps({
            "provider": "The Movie Database (TMDB)",
            "api_version": "3",
            "base_url": "https://api.themoviedb.org/3",
            "auth": "v4 Bearer read-access token (server-side only)",
            "image_base_url": "https://image.tmdb.org/t/p/{size}{path}",
            "attribution": "This product uses the TMDB API but is not endorsed or certified by TMDB.",
            "watch_provider_attribution": "Watch provider data by JustWatch.",
        })

    @mcp.resource("cinemcp://capabilities", name="capabilities", mime_type="application/json",
                  description="What this server can do: tool names grouped by category.")
    async def capabilities() -> str:
        tools = await mcp.list_tools()
        return json.dumps({
            "name": APP_NAME,
            "tools": sorted(t.name for t in tools),
            "notes": [
                "Genre names are accepted wherever genres are filters.",
                "List results include page and total_pages.",
                "Errors are returned as {ok: false, error: {type, message}}.",
            ],
        })
