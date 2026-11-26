"""MCP server tools over a real in-memory MCP client session (mocked TMDB).

The session is opened inside each test (not in a fixture) because anyio cancel scopes
must be entered and exited in the same task.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import pytest
from mcp import ClientSession
from mcp.shared.memory import create_connected_server_and_client_session

from mcp_client.client import parse_tool_result
from mcp_server import common
from mcp_server.server import build_server
from tmdb import TMDBServices
from tests.conftest import Recorder

EXPECTED_TOOLS = {
    "search_movies", "get_movie_details", "get_popular_movies", "get_top_rated_movies",
    "get_upcoming_movies", "get_now_playing_movies", "get_movie_credits",
    "get_movie_recommendations", "get_similar_movies", "get_movie_videos", "get_movie_reviews",
    "search_tv_shows", "get_tv_details", "get_popular_tv_shows", "get_top_rated_tv_shows",
    "get_airing_today_tv_shows", "get_tv_credits", "get_tv_recommendations",
    "get_tv_season_details", "get_tv_episode_details", "search_people", "get_person_details",
    "get_person_movie_credits", "get_person_tv_credits", "discover_movies", "discover_tv_shows",
    "get_movie_genres", "get_tv_genres", "get_trending_movies", "get_trending_tv_shows",
    "get_trending_people", "search_multi", "get_collection_details", "get_movie_watch_providers",
}

OpenSession = Callable[[], Any]


@pytest.fixture
def open_session(make_services: Callable[[Recorder], TMDBServices], recorder: Recorder) -> OpenSession:
    @asynccontextmanager
    async def _open() -> AsyncIterator[ClientSession]:
        svc = make_services(recorder)
        await svc.client.open()
        common.set_services(svc)
        try:
            async with create_connected_server_and_client_session(build_server()) as s:
                yield s
        finally:
            await common.close_services()
    return _open


async def call(session: ClientSession, name: str, args: dict[str, Any]) -> dict[str, Any]:
    return parse_tool_result(await session.call_tool(name, args))


async def test_all_tools_registered(open_session: OpenSession) -> None:
    async with open_session() as session:
        tools = {t.name: t for t in (await session.list_tools()).tools}
    assert EXPECTED_TOOLS <= set(tools)
    assert tools["search_movies"].description
    assert "query" in tools["search_movies"].inputSchema["properties"]


async def test_resources_and_prompts(open_session: OpenSession) -> None:
    async with open_session() as session:
        uris = {str(r.uri) for r in (await session.list_resources()).resources}
        prompts = {p.name for p in (await session.list_prompts()).prompts}
        p = await session.get_prompt("movie_comparison_prompt", {"movie_a": "A", "movie_b": "B"})
        genres = await session.read_resource("cinemcp://genres/movie")  # type: ignore[arg-type]
    assert {"cinemcp://genres/movie", "cinemcp://genres/tv", "cinemcp://languages",
            "cinemcp://api/info", "cinemcp://capabilities"} <= uris
    assert {"movie_recommendation_prompt", "movie_comparison_prompt",
            "movie_research_prompt", "actor_filmography_prompt"} <= prompts
    assert "get_movie_details" in p.messages[0].content.text  # type: ignore[union-attr]
    assert "Science Fiction" in genres.contents[0].text  # type: ignore[union-attr]


async def test_search_movies_trimmed_payload(open_session: OpenSession) -> None:
    async with open_session() as session:
        r = await call(session, "search_movies", {"query": "Interstellar", "limit": 1})
    assert r["ok"] is True and r["page"] == 1 and r["total_pages"] == 3
    assert len(r["results"]) == 1
    item = r["results"][0]
    assert set(item) <= {"id", "media_type", "title", "year", "release_date", "rating", "vote_count",
                         "popularity", "overview", "genres", "poster_url", "backdrop_url"}
    assert item["genres"] == ["Science Fiction"]


async def test_discover_accepts_genre_names(open_session: OpenSession, recorder: Recorder) -> None:
    async with open_session() as session:
        r = await call(session, "discover_movies", {"filters": {"genres": ["Sci-Fi"], "year_from": 2016}})
    assert r["ok"]
    assert recorder.calls_to("/3/discover/movie")[-1].url.params["with_genres"] == "878"


async def test_not_found_returns_structured_error(open_session: OpenSession) -> None:
    async with open_session() as session:
        r = await call(session, "get_movie_details", {"movie_id": 424242})
    assert r["ok"] is False and r["error"]["type"] == "TMDBNotFound"


async def test_invalid_genre_structured_error(open_session: OpenSession) -> None:
    async with open_session() as session:
        r = await call(session, "discover_movies", {"filters": {"genres": ["Nope"]}})
    assert r["ok"] is False and r["error"]["type"] == "InvalidInput"


async def test_input_validation_rejected(open_session: OpenSession) -> None:
    async with open_session() as session:
        res = await session.call_tool("get_movie_details", {"movie_id": -5})
    assert res.isError


async def test_director_filmography_filter(open_session: OpenSession) -> None:
    async with open_session() as session:
        r = await call(session, "get_person_movie_credits",
                       {"person_id": 525, "role": "crew", "department": "Directing", "sort_by": "rating"})
    assert [c["title"] for c in r["crew"]] == ["Interstellar", "Memento"]
    assert "cast" not in r


async def test_two_actor_intersection_via_credits(open_session: OpenSession) -> None:
    async with open_session() as session:
        a = await call(session, "get_person_movie_credits", {"person_id": 6193, "role": "cast", "limit": 200})
        b = await call(session, "get_person_movie_credits", {"person_id": 2524, "role": "cast", "limit": 200})
    common_titles = {c["title"] for c in a["cast"]} & {c["title"] for c in b["cast"]}
    assert common_titles == {"Inception", "The Revenant"}
