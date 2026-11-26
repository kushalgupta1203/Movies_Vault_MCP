"""TV endpoints (including seasons and episodes)."""

from __future__ import annotations

from typing import Any

from tmdb.base import BaseService
from tmdb.models import (
    Credits,
    MediaDetails,
    MediaSummary,
    Page,
    profile_url,
    truncate,
    year_of,
    image_url,
)


class TVService(BaseService):
    async def details(self, tv_id: int, language: str | None = None) -> MediaDetails:
        return await self.media_details("tv", tv_id, language)

    async def popular(self, page: int = 1, language: str | None = None) -> Page[MediaSummary]:
        return await self.media_list("/tv/popular", "tv", {"page": page, "language": language})

    async def top_rated(self, page: int = 1, language: str | None = None) -> Page[MediaSummary]:
        return await self.media_list("/tv/top_rated", "tv", {"page": page, "language": language})

    async def airing_today(self, page: int = 1, language: str | None = None) -> Page[MediaSummary]:
        return await self.media_list("/tv/airing_today", "tv", {"page": page, "language": language})

    async def credits_for(self, tv_id: int, cast_limit: int = 20) -> Credits:
        return await self.credits("tv", tv_id, cast_limit)

    async def recommendations(self, tv_id: int, page: int = 1) -> Page[MediaSummary]:
        return await self.media_list(f"/tv/{tv_id}/recommendations", "tv", {"page": page})

    async def season(self, tv_id: int, season_number: int) -> dict[str, Any]:
        raw = await self._c.get(f"/tv/{tv_id}/season/{season_number}")
        return {
            "tv_id": tv_id,
            "season_number": raw.get("season_number"),
            "name": raw.get("name"),
            "air_date": raw.get("air_date"),
            "overview": truncate(raw.get("overview")),
            "poster_url": image_url(raw.get("poster_path"), "w342"),
            "episodes": [
                {
                    "episode_number": e.get("episode_number"),
                    "name": e.get("name"),
                    "air_date": e.get("air_date"),
                    "runtime": e.get("runtime"),
                    "rating": round(e["vote_average"], 1) if e.get("vote_average") else None,
                }
                for e in raw.get("episodes", [])
            ],
        }

    async def episode(self, tv_id: int, season_number: int, episode_number: int) -> dict[str, Any]:
        raw = await self._c.get(f"/tv/{tv_id}/season/{season_number}/episode/{episode_number}")
        return {
            "tv_id": tv_id,
            "season_number": raw.get("season_number"),
            "episode_number": raw.get("episode_number"),
            "name": raw.get("name"),
            "air_date": raw.get("air_date"),
            "year": year_of(raw.get("air_date")),
            "runtime": raw.get("runtime"),
            "rating": round(raw["vote_average"], 1) if raw.get("vote_average") else None,
            "vote_count": raw.get("vote_count"),
            "overview": truncate(raw.get("overview"), 600),
            "still_url": image_url(raw.get("still_path"), "w780"),
            "guest_stars": [
                {"name": g["name"], "character": g.get("character"),
                 "profile_url": profile_url(g.get("profile_path"))}
                for g in raw.get("guest_stars", [])[:8]
            ],
        }
