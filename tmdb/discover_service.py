"""Discover endpoints (movie + TV) with genre-name resolution."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, model_validator

from tmdb.base import BaseService
from tmdb.models import MediaSummary, Page

MOVIE_SORTS = {
    "popularity.desc", "popularity.asc", "vote_average.desc", "vote_average.asc",
    "vote_count.desc", "vote_count.asc", "primary_release_date.desc",
    "primary_release_date.asc", "revenue.desc", "revenue.asc",
}
TV_SORTS = {
    "popularity.desc", "popularity.asc", "vote_average.desc", "vote_average.asc",
    "vote_count.desc", "vote_count.asc", "first_air_date.desc", "first_air_date.asc",
}


class DiscoverFilters(BaseModel):
    """Filters accepted by discover_movies / discover_tv_shows."""

    genres: list[str | int] | None = Field(
        default=None, description="Genre names (e.g. 'Sci-Fi', 'Thriller') or TMDB ids; ALL must match."
    )
    year: int | None = Field(default=None, ge=1870, le=2100, description="Exact release year.")
    year_from: int | None = Field(default=None, ge=1870, le=2100, description="Released in/after this year.")
    year_to: int | None = Field(default=None, ge=1870, le=2100, description="Released in/before this year.")
    min_rating: float | None = Field(default=None, ge=0, le=10, description="vote_average.gte")
    min_votes: int | None = Field(default=None, ge=0, description="vote_count.gte")
    language: str | None = Field(default=None, description="Response language, e.g. 'en-US'.")
    original_language: str | None = Field(default=None, description="ISO 639-1 code, e.g. 'ko'.")
    sort_by: str = Field(default="popularity.desc")
    min_runtime: int | None = Field(default=None, ge=0, description="Minutes (with_runtime.gte)")
    max_runtime: int | None = Field(default=None, ge=0, description="Minutes (with_runtime.lte)")
    certification: str | None = Field(default=None, description="e.g. 'PG-13' (movies; needs certification_country).")
    certification_country: str | None = Field(default="US")
    watch_region: str | None = Field(default=None, description="ISO 3166-1 country, e.g. 'US'.")
    with_watch_providers: list[int] | None = Field(default=None, description="Provider ids (needs watch_region).")
    with_people: list[int] | None = Field(default=None, description="Person ids (cast or crew), movies only; ALL must match.")
    with_cast: list[int] | None = Field(default=None, description="Cast person ids, movies only; ALL must match.")
    with_crew: list[int] | None = Field(default=None, description="Crew person ids, movies only.")
    page: int = Field(default=1, ge=1, le=500)

    @model_validator(mode="after")
    def _check_range(self) -> "DiscoverFilters":
        if self.year_from and self.year_to and self.year_from > self.year_to:
            raise ValueError("year_from must be <= year_to")
        if self.min_runtime and self.max_runtime and self.min_runtime > self.max_runtime:
            raise ValueError("min_runtime must be <= max_runtime")
        return self


class DiscoverService(BaseService):
    async def movies(self, f: DiscoverFilters) -> Page[MediaSummary]:
        if f.sort_by not in MOVIE_SORTS:
            raise ValueError(f"sort_by must be one of {sorted(MOVIE_SORTS)}")
        genre_ids = await self._misc.resolve_genres("movie", f.genres)
        params: dict[str, Any] = {
            "with_genres": genre_ids or None,  # comma = AND
            "primary_release_year": f.year,
            "primary_release_date.gte": f"{f.year_from}-01-01" if f.year_from else None,
            "primary_release_date.lte": f"{f.year_to}-12-31" if f.year_to else None,
            "vote_average.gte": f.min_rating,
            "vote_count.gte": f.min_votes,
            "language": f.language,
            "with_original_language": f.original_language,
            "sort_by": f.sort_by,
            "with_runtime.gte": f.min_runtime,
            "with_runtime.lte": f.max_runtime,
            "certification": f.certification,
            "certification_country": f.certification_country if f.certification else None,
            "watch_region": f.watch_region,
            "with_watch_providers": "|".join(map(str, f.with_watch_providers))
            if f.with_watch_providers else None,
            "with_people": f.with_people,
            "with_cast": f.with_cast,
            "with_crew": f.with_crew,
            "include_adult": False,
            "page": f.page,
        }
        return await self.media_list("/discover/movie", "movie", params)

    async def tv(self, f: DiscoverFilters) -> Page[MediaSummary]:
        if f.sort_by not in TV_SORTS:
            raise ValueError(f"sort_by must be one of {sorted(TV_SORTS)}")
        genre_ids = await self._misc.resolve_genres("tv", f.genres)
        params: dict[str, Any] = {
            "with_genres": genre_ids or None,
            "first_air_date_year": f.year,
            "first_air_date.gte": f"{f.year_from}-01-01" if f.year_from else None,
            "first_air_date.lte": f"{f.year_to}-12-31" if f.year_to else None,
            "vote_average.gte": f.min_rating,
            "vote_count.gte": f.min_votes,
            "language": f.language,
            "with_original_language": f.original_language,
            "sort_by": f.sort_by,
            "with_runtime.gte": f.min_runtime,
            "with_runtime.lte": f.max_runtime,
            "watch_region": f.watch_region,
            "with_watch_providers": "|".join(map(str, f.with_watch_providers))
            if f.with_watch_providers else None,
            "include_adult": False,
            "page": f.page,
        }
        return await self.media_list("/discover/tv", "tv", params)
