"""Trending endpoints."""

from __future__ import annotations

from typing import Literal

from tmdb.base import BaseService
from tmdb.models import MediaSummary, Page, PersonSummary, to_page, to_person_summary

Window = Literal["day", "week"]


class TrendingService(BaseService):
    async def movies(self, window: Window = "week", page: int = 1) -> Page[MediaSummary]:
        return await self.media_list(f"/trending/movie/{window}", "movie", {"page": page})

    async def tv(self, window: Window = "week", page: int = 1) -> Page[MediaSummary]:
        return await self.media_list(f"/trending/tv/{window}", "tv", {"page": page})

    async def people(self, window: Window = "week", page: int = 1) -> Page[PersonSummary]:
        raw = await self._c.get(f"/trending/person/{window}", {"page": page})
        return to_page(raw, [to_person_summary(r) for r in raw.get("results", [])])
