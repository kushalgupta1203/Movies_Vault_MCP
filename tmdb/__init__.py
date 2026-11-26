"""TMDB service layer. Use `TMDBServices` as an async context manager."""

from __future__ import annotations

from types import TracebackType

import httpx

from config.settings import Settings
from tmdb.client import (
    TMDBAuthError,
    TMDBClient,
    TMDBError,
    TMDBNotFound,
    TMDBRateLimited,
    TMDBResponseError,
    TMDBServerError,
)
from tmdb.discover_service import DiscoverFilters, DiscoverService
from tmdb.misc_service import MiscService
from tmdb.movie_service import MovieService
from tmdb.people_service import PeopleService
from tmdb.search_service import SearchService
from tmdb.trending_service import TrendingService
from tmdb.tv_service import TVService


class TMDBServices:
    """Bundles one shared client and all services."""

    def __init__(
        self, settings: Settings | None = None, *, transport: httpx.AsyncBaseTransport | None = None,
        backoff_base: float = 0.5,
    ) -> None:
        self.client = TMDBClient(settings, transport=transport, backoff_base=backoff_base)
        self.misc = MiscService(self.client)
        self.movies = MovieService(self.client, self.misc)
        self.tv = TVService(self.client, self.misc)
        self.people = PeopleService(self.client, self.misc)
        self.search = SearchService(self.client, self.misc)
        self.discover = DiscoverService(self.client, self.misc)
        self.trending = TrendingService(self.client, self.misc)

    async def __aenter__(self) -> "TMDBServices":
        await self.client.open()
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        await self.client.close()


__all__ = [
    "TMDBServices", "TMDBClient", "DiscoverFilters", "TMDBError", "TMDBAuthError",
    "TMDBNotFound", "TMDBRateLimited", "TMDBServerError", "TMDBResponseError",
]
