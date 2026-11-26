"""Search endpoints: movie, tv, person, multi, collection, company, keyword."""

from __future__ import annotations

from typing import Any

from tmdb.base import BaseService
from tmdb.models import (
    MediaSummary,
    Page,
    PersonSummary,
    image_url,
    to_media_summary,
    to_page,
    to_person_summary,
)


class SearchService(BaseService):
    async def movies(
        self,
        query: str,
        page: int = 1,
        year: int | None = None,
        language: str | None = None,
        region: str | None = None,
        include_adult: bool = False,
    ) -> Page[MediaSummary]:
        return await self.media_list(
            "/search/movie",
            "movie",
            {"query": query, "page": page, "primary_release_year": year, "language": language,
             "region": region, "include_adult": include_adult},
        )

    async def tv(
        self,
        query: str,
        page: int = 1,
        first_air_date_year: int | None = None,
        language: str | None = None,
    ) -> Page[MediaSummary]:
        return await self.media_list(
            "/search/tv",
            "tv",
            {"query": query, "page": page, "first_air_date_year": first_air_date_year,
             "language": language},
        )

    async def multi(self, query: str, page: int = 1) -> Page[dict[str, Any]]:
        raw = await self._c.get("/search/multi", {"query": query, "page": page})
        gm_movie = await self._misc.genre_map("movie")
        gm_tv = await self._misc.genre_map("tv")
        items: list[dict[str, Any]] = []
        for r in raw.get("results", []):
            mt = r.get("media_type")
            if mt == "movie":
                items.append(to_media_summary(r, "movie", gm_movie).model_dump())
            elif mt == "tv":
                items.append(to_media_summary(r, "tv", gm_tv).model_dump())
            elif mt == "person":
                items.append({"media_type": "person", **to_person_summary(r).model_dump()})
        return to_page(raw, items)

    async def collections(self, query: str, page: int = 1) -> Page[dict[str, Any]]:
        raw = await self._c.get("/search/collection", {"query": query, "page": page})
        return to_page(
            raw,
            [{"id": r["id"], "name": r.get("name"),
              "poster_url": image_url(r.get("poster_path"), "w342")} for r in raw.get("results", [])],
        )

    async def companies(self, query: str, page: int = 1) -> Page[dict[str, Any]]:
        raw = await self._c.get("/search/company", {"query": query, "page": page})
        return to_page(
            raw,
            [{"id": r["id"], "name": r.get("name"), "country": r.get("origin_country")}
             for r in raw.get("results", [])],
        )

    async def keywords(self, query: str, page: int = 1) -> Page[dict[str, Any]]:
        raw = await self._c.get("/search/keyword", {"query": query, "page": page})
        return to_page(raw, [{"id": r["id"], "name": r.get("name")} for r in raw.get("results", [])])


__all__ = ["SearchService", "PersonSummary"]
