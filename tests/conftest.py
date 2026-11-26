"""Shared fixtures. No test touches the network: all HTTP goes through mock transports."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest

from config.settings import Settings
from tmdb import TMDBServices

FAKE_TOKEN = "fake-test-token-abc123"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail loudly if any test tries to open a real internet connection."""
    import socket

    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> Any:
        if self.family in (socket.AF_INET, socket.AF_INET6):
            raise RuntimeError(f"Network access attempted in tests: {address!r}")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("DNS in tests")))

MOVIE_GENRES = {"genres": [{"id": 28, "name": "Action"}, {"id": 878, "name": "Science Fiction"},
                           {"id": 53, "name": "Thriller"}, {"id": 18, "name": "Drama"}]}
TV_GENRES = {"genres": [{"id": 10759, "name": "Action & Adventure"},
                        {"id": 10765, "name": "Sci-Fi & Fantasy"}, {"id": 18, "name": "Drama"}]}


def movie(id_: int, title: str, year: int, rating: float = 8.0, genre_ids: list[int] | None = None) -> dict[str, Any]:
    return {"id": id_, "title": title, "release_date": f"{year}-05-01", "vote_average": rating,
            "vote_count": 1000, "popularity": 50.0, "overview": "x" * 600,
            "genre_ids": genre_ids or [878], "poster_path": f"/p{id_}.jpg", "backdrop_path": None}


def paged(results: list[dict[str, Any]], page: int = 1, total_pages: int = 3) -> dict[str, Any]:
    return {"page": page, "total_pages": total_pages, "total_results": 55, "results": results}


DEFAULT_ROUTES: dict[str, Any] = {
    "/3/genre/movie/list": MOVIE_GENRES,
    "/3/genre/tv/list": TV_GENRES,
    "/3/search/movie": paged([movie(157336, "Interstellar", 2014), movie(27205, "Inception", 2010)]),
    "/3/discover/movie": paged([movie(1, "Arrival", 2016)]),
    "/3/movie/157336": {
        **movie(157336, "Interstellar", 2014, 8.5), "genres": [{"id": 878, "name": "Science Fiction"}],
        "runtime": 169, "tagline": "Mankind was born on Earth.",
        "credits": {"cast": [{"id": 10297, "name": "Matthew McConaughey", "character": "Cooper"}],
                    "crew": [{"id": 525, "name": "Christopher Nolan", "job": "Director",
                              "department": "Directing"}]},
        "videos": {"results": [{"name": "Trailer", "site": "YouTube", "type": "Trailer",
                                "key": "zSWdZVtXT7E", "official": True}]},
    },
    "/3/person/6193/movie_credits": {"cast": [movie(27205, "Inception", 2010), movie(281957, "The Revenant", 2015),
                                              movie(597, "Titanic", 1997)], "crew": []},
    "/3/person/2524/movie_credits": {"cast": [movie(27205, "Inception", 2010), movie(281957, "The Revenant", 2015),
                                              movie(49026, "The Dark Knight Rises", 2012)], "crew": []},
    "/3/person/525/movie_credits": {
        "cast": [],
        "crew": [
            {**movie(157336, "Interstellar", 2014, 8.5), "job": "Writer", "department": "Writing"},
            {**movie(157336, "Interstellar", 2014, 8.5), "job": "Director", "department": "Directing"},
            {**movie(77, "Memento", 2000, 8.2), "job": "Director", "department": "Directing"},
            {**movie(999, "Some Produced Film", 2019, 6.0), "job": "Producer", "department": "Production"},
        ],
    },
}


class Recorder:
    """Mock TMDB: records requests and serves canned JSON by path."""

    def __init__(self, routes: dict[str, Any] | None = None) -> None:
        self.routes = {**DEFAULT_ROUTES, **(routes or {})}
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        handler = self.routes.get(request.url.path)
        if handler is None:
            return httpx.Response(404, json={"status_message": "The resource could not be found."})
        if callable(handler):
            return handler(request)
        return httpx.Response(200, content=json.dumps(handler), headers={"content-type": "application/json"})

    def calls_to(self, path: str) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path == path]


@pytest.fixture
def settings() -> Settings:
    return Settings(TMDB_API_READ_ACCESS_TOKEN=FAKE_TOKEN, GEMINI_API_KEY="fake-gemini",
                    TMDB_MAX_RETRIES=2)  # type: ignore[call-arg]


@pytest.fixture
def recorder() -> Recorder:
    return Recorder()


@pytest.fixture
def make_services(settings: Settings) -> Callable[[Recorder], TMDBServices]:
    def _make(rec: Recorder) -> TMDBServices:
        return TMDBServices(settings, transport=httpx.MockTransport(rec), backoff_base=0)
    return _make


@pytest.fixture
async def services(make_services: Callable[[Recorder], TMDBServices],
                   recorder: Recorder) -> AsyncIterator[TMDBServices]:
    async with make_services(recorder) as s:
        yield s
