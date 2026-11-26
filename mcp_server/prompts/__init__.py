"""Reusable MCP prompts."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP


def register_all(mcp: FastMCP) -> None:
    @mcp.prompt(description="Recommend movies from preferred genres and constraints.")
    def movie_recommendation_prompt(
        genres: str, min_rating: str = "7", year_from: str = "", count: str = "10"
    ) -> str:
        yr = f" released in or after {year_from}" if year_from else ""
        return (
            f"Recommend {count} movies in the genres: {genres}{yr}, rated at least {min_rating}/10.\n"
            "Use discover_movies with genre names, min_rating, min_votes=300 and "
            "sort_by='vote_average.desc'. For each pick give title, year, rating and a one-line reason."
        )

    @mcp.prompt(description="Compare two movies side by side.")
    def movie_comparison_prompt(movie_a: str, movie_b: str) -> str:
        return (
            f"Compare '{movie_a}' and '{movie_b}'.\n"
            "1. search_movies for each title to get ids.\n"
            "2. get_movie_details for both.\n"
            "3. Present a table: rating, vote count, popularity, runtime, year, genres, directors.\n"
            "4. Finish with a short verdict on who would prefer which."
        )

    @mcp.prompt(description="Deep research on a single movie.")
    def movie_research_prompt(title: str) -> str:
        return (
            f"Research the movie '{title}'.\n"
            "Use search_movies, then get_movie_details, get_movie_credits, get_movie_videos, "
            "get_movie_reviews and get_movie_watch_providers. Summarise plot, cast & crew, reception, "
            "trailer link and where to watch."
        )

    @mcp.prompt(description="Build an actor's or director's filmography.")
    def actor_filmography_prompt(name: str, role: str = "cast", top_n: str = "10") -> str:
        return (
            f"Build the filmography of {name}.\n"
            f"search_people to get the id, then get_person_movie_credits(role='{role}', "
            f"sort_by='rating', limit={top_n}). Use role='crew' with department='Directing' for "
            "directors. List title, year, role and rating."
        )
