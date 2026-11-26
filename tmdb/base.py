"""Shared service base: paged media-list fetching and detail mapping."""

from __future__ import annotations

from typing import Any, Literal

from tmdb.client import TMDBClient
from tmdb.misc_service import MiscService
from tmdb.models import (
    CastMember,
    Credits,
    CrewMember,
    MediaDetails,
    MediaSummary,
    Page,
    profile_url,
    to_media_summary,
    to_page,
    to_video,
    year_of,
    truncate,
    poster_url,
    backdrop_url,
)

MediaKind = Literal["movie", "tv"]

KEY_CREW_JOBS = {"Director", "Writer", "Screenplay", "Producer", "Executive Producer",
                 "Original Music Composer", "Director of Photography", "Creator"}


class BaseService:
    def __init__(self, client: TMDBClient, misc: MiscService) -> None:
        self._c = client
        self._misc = misc

    async def media_list(
        self, path: str, kind: MediaKind, params: dict[str, Any] | None = None, limit: int | None = None
    ) -> Page[MediaSummary]:
        """Fetch a TMDB paged list and map it to trimmed summaries."""
        raw = await self._c.get(path, params)
        gm = await self._misc.genre_map(kind)
        items = [to_media_summary(r, kind, gm) for r in raw.get("results", [])]
        if limit:
            items = items[:limit]
        return to_page(raw, items)

    async def media_details(
        self, kind: MediaKind, media_id: int, language: str | None = None
    ) -> MediaDetails:
        raw = await self._c.get(
            f"/{kind}/{media_id}",
            {"append_to_response": "credits,videos", "language": language},
        )
        base = to_media_summary(raw, kind)
        credits = raw.get("credits", {})
        crew = credits.get("crew", [])
        directors = [c["name"] for c in crew if c.get("job") == "Director"]
        if kind == "tv" and not directors:
            directors = [c["name"] for c in raw.get("created_by", [])]
        videos = [to_video(v) for v in raw.get("videos", {}).get("results", [])]
        trailers = [v for v in videos if v.type == "Trailer" and v.url]
        trailers.sort(key=lambda v: not v.official)
        runtime = raw.get("runtime")
        if kind == "tv":
            rt = raw.get("episode_run_time") or []
            runtime = rt[0] if rt else None
        coll = raw.get("belongs_to_collection")
        return MediaDetails(
            **base.model_dump(exclude={"overview"}),
            overview=truncate(raw.get("overview"), 1200),
            tagline=raw.get("tagline") or None,
            runtime=runtime,
            status=raw.get("status"),
            original_language=raw.get("original_language"),
            budget=raw.get("budget") or None,
            revenue=raw.get("revenue") or None,
            homepage=raw.get("homepage") or None,
            number_of_seasons=raw.get("number_of_seasons"),
            number_of_episodes=raw.get("number_of_episodes"),
            seasons=[
                {
                    "season_number": s.get("season_number"),
                    "name": s.get("name"),
                    "episode_count": s.get("episode_count"),
                    "air_date": s.get("air_date"),
                }
                for s in raw.get("seasons", [])
            ],
            collection={"id": coll["id"], "name": coll["name"]} if coll else None,
            directors=directors,
            top_cast=[c["name"] for c in credits.get("cast", [])[:8]],
            trailer_url=trailers[0].url if trailers else None,
            imdb_id=raw.get("imdb_id"),
        )

    async def credits(self, kind: MediaKind, media_id: int, cast_limit: int = 20) -> Credits:
        raw = await self._c.get(f"/{kind}/{media_id}/credits")
        cast = [
            CastMember(
                id=c["id"],
                name=c["name"],
                character=c.get("character") or None,
                order=c.get("order"),
                profile_url=profile_url(c.get("profile_path")),
            )
            for c in raw.get("cast", [])[:cast_limit]
        ]
        crew = [
            CrewMember(
                id=c["id"],
                name=c["name"],
                job=c.get("job"),
                department=c.get("department"),
                profile_url=profile_url(c.get("profile_path")),
            )
            for c in raw.get("crew", [])
            if c.get("job") in KEY_CREW_JOBS
        ][:20]
        return Credits(id=raw.get("id", media_id), cast=cast, crew=crew)


__all__ = ["BaseService", "MediaKind", "year_of", "poster_url", "backdrop_url"]
