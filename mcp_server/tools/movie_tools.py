"""Movie tools."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from mcp_server.common import limit_page, run_tool, to_jsonable

MovieId = Annotated[int, Field(gt=0, description="TMDB movie id (use search_movies to find it).")]
PageNo = Annotated[int, Field(ge=1, le=500, description="Result page (20 items per page).")]
Limit = Annotated[int, Field(ge=1, le=20, description="Max items to return from the page.")]
Region = Annotated[str | None, Field(description="ISO 3166-1 region, e.g. 'US', 'IN'.")]


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def search_movies(
        query: Annotated[str, Field(min_length=1, max_length=200, description="Movie title to search.")],
        year: Annotated[int | None, Field(ge=1870, le=2100, description="Primary release year.")] = None,
        page: PageNo = 1,
        limit: Limit = 10,
    ) -> dict[str, Any]:
        """Search movies by title. Returns id, title, year, rating, genres, overview, poster_url."""
        async def body(s):
            return limit_page(to_jsonable(await s.search.movies(query, page=page, year=year)), limit)
        return await run_tool("search_movies", body)

    @mcp.tool()
    async def get_movie_details(movie_id: MovieId) -> dict[str, Any]:
        """Full details for one movie: runtime, genres, rating, votes, popularity, directors,
        top cast, trailer URL, collection, budget/revenue, tagline, overview."""
        return await run_tool("get_movie_details", lambda s: s.movies.details(movie_id))

    @mcp.tool()
    async def get_popular_movies(page: PageNo = 1, region: Region = None, limit: Limit = 20) -> dict[str, Any]:
        """Currently popular movies on TMDB."""
        async def body(s):
            return limit_page(to_jsonable(await s.movies.popular(page, region)), limit)
        return await run_tool("get_popular_movies", body)

    @mcp.tool()
    async def get_top_rated_movies(page: PageNo = 1, region: Region = None, limit: Limit = 20) -> dict[str, Any]:
        """All-time top rated movies on TMDB."""
        async def body(s):
            return limit_page(to_jsonable(await s.movies.top_rated(page, region)), limit)
        return await run_tool("get_top_rated_movies", body)

    @mcp.tool()
    async def get_upcoming_movies(page: PageNo = 1, region: Region = None, limit: Limit = 20) -> dict[str, Any]:
        """Movies releasing soon in theatres."""
        async def body(s):
            return limit_page(to_jsonable(await s.movies.upcoming(page, region)), limit)
        return await run_tool("get_upcoming_movies", body)

    @mcp.tool()
    async def get_now_playing_movies(page: PageNo = 1, region: Region = None, limit: Limit = 20) -> dict[str, Any]:
        """Movies currently in theatres."""
        async def body(s):
            return limit_page(to_jsonable(await s.movies.now_playing(page, region)), limit)
        return await run_tool("get_now_playing_movies", body)

    @mcp.tool()
    async def get_movie_credits(
        movie_id: MovieId,
        cast_limit: Annotated[int, Field(ge=1, le=50)] = 15,
    ) -> dict[str, Any]:
        """Cast (with character names) and key crew (director, writers, producers, composer)."""
        return await run_tool("get_movie_credits", lambda s: s.movies.credits_for(movie_id, cast_limit))

    @mcp.tool()
    async def get_movie_recommendations(movie_id: MovieId, page: PageNo = 1, limit: Limit = 10) -> dict[str, Any]:
        """TMDB recommendations based on a movie (good for 'movies like X')."""
        async def body(s):
            return limit_page(to_jsonable(await s.movies.recommendations(movie_id, page)), limit)
        return await run_tool("get_movie_recommendations", body)

    @mcp.tool()
    async def get_similar_movies(movie_id: MovieId, page: PageNo = 1, limit: Limit = 10) -> dict[str, Any]:
        """Movies similar to a movie by genres/keywords."""
        async def body(s):
            return limit_page(to_jsonable(await s.movies.similar(movie_id, page)), limit)
        return await run_tool("get_similar_movies", body)

    @mcp.tool()
    async def get_movie_videos(movie_id: MovieId) -> dict[str, Any]:
        """Trailers, teasers and clips with watch URLs (trailers first)."""
        async def body(s):
            return {"movie_id": movie_id, "videos": await s.movies.videos(movie_id)}
        return await run_tool("get_movie_videos", body)

    @mcp.tool()
    async def get_movie_reviews(movie_id: MovieId, page: PageNo = 1, limit: Limit = 5) -> dict[str, Any]:
        """User reviews for a movie (content truncated)."""
        async def body(s):
            return limit_page(to_jsonable(await s.movies.reviews(movie_id, page)), limit)
        return await run_tool("get_movie_reviews", body)
