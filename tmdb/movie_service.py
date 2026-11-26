"""Movie endpoints."""

from __future__ import annotations

from typing import Any

from tmdb.base import BaseService
from tmdb.models import Credits, MediaDetails, MediaSummary, Page, Review, Video, to_page, to_video, truncate


class MovieService(BaseService):
    async def details(self, movie_id: int, language: str | None = None) -> MediaDetails:
        return await self.media_details("movie", movie_id, language)

    async def _chart(
        self, name: str, page: int, region: str | None, language: str | None
    ) -> Page[MediaSummary]:
        return await self.media_list(
            f"/movie/{name}", "movie", {"page": page, "region": region, "language": language}
        )

    async def popular(self, page: int = 1, region: str | None = None, language: str | None = None):
        return await self._chart("popular", page, region, language)

    async def top_rated(self, page: int = 1, region: str | None = None, language: str | None = None):
        return await self._chart("top_rated", page, region, language)

    async def upcoming(self, page: int = 1, region: str | None = None, language: str | None = None):
        return await self._chart("upcoming", page, region, language)

    async def now_playing(self, page: int = 1, region: str | None = None, language: str | None = None):
        return await self._chart("now_playing", page, region, language)

    async def credits_for(self, movie_id: int, cast_limit: int = 20) -> Credits:
        return await self.credits("movie", movie_id, cast_limit)

    async def recommendations(self, movie_id: int, page: int = 1) -> Page[MediaSummary]:
        return await self.media_list(f"/movie/{movie_id}/recommendations", "movie", {"page": page})

    async def similar(self, movie_id: int, page: int = 1) -> Page[MediaSummary]:
        return await self.media_list(f"/movie/{movie_id}/similar", "movie", {"page": page})

    async def videos(self, movie_id: int) -> list[Video]:
        raw: dict[str, Any] = await self._c.get(f"/movie/{movie_id}/videos")
        vids = [to_video(v) for v in raw.get("results", [])]
        vids.sort(key=lambda v: (v.type != "Trailer", not v.official))
        return vids[:10]

    async def reviews(self, movie_id: int, page: int = 1) -> Page[Review]:
        raw = await self._c.get(f"/movie/{movie_id}/reviews", {"page": page})
        items = [
            Review(
                author=r.get("author", ""),
                rating=(r.get("author_details") or {}).get("rating"),
                created_at=r.get("created_at"),
                content=truncate(r.get("content"), 600),
            )
            for r in raw.get("results", [])
        ]
        return to_page(raw, items)
