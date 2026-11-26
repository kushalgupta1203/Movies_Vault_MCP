"""People endpoints."""

from __future__ import annotations

from typing import Any, Literal

from tmdb.client import TMDBClient
from tmdb.misc_service import MiscService
from tmdb.models import (
    Page,
    PersonCredit,
    PersonDetails,
    image_url,
    poster_url,
    profile_url,
    to_page,
    to_person_summary,
    truncate,
    year_of,
)


def _credit(raw: dict[str, Any], role: str | None, dept: str | None) -> PersonCredit:
    media_type: Literal["movie", "tv"] = "movie" if raw.get("media_type", "movie") == "movie" else "tv"
    date = raw.get("release_date") if media_type == "movie" else raw.get("first_air_date")
    return PersonCredit(
        id=raw["id"],
        media_type=media_type,
        title=raw.get("title") or raw.get("name") or "Untitled",
        year=year_of(date),
        role=role or None,
        department=dept,
        rating=round(raw["vote_average"], 1) if raw.get("vote_average") else None,
        vote_count=raw.get("vote_count"),
        popularity=round(raw["popularity"], 1) if raw.get("popularity") is not None else None,
        poster_url=poster_url(raw.get("poster_path")),
    )


class PeopleService:
    def __init__(self, client: TMDBClient, misc: MiscService) -> None:
        self._c = client
        self._misc = misc

    async def details(self, person_id: int) -> PersonDetails:
        raw = await self._c.get(f"/person/{person_id}")
        return PersonDetails(
            id=raw["id"],
            name=raw.get("name", ""),
            known_for_department=raw.get("known_for_department"),
            popularity=raw.get("popularity"),
            profile_url=profile_url(raw.get("profile_path")),
            biography=truncate(raw.get("biography"), 1500),
            birthday=raw.get("birthday"),
            deathday=raw.get("deathday"),
            place_of_birth=raw.get("place_of_birth"),
            gender=raw.get("gender"),
            also_known_as=(raw.get("also_known_as") or [])[:5],
        )

    async def combined_credits(
        self, person_id: int, media: Literal["movie", "tv", "all"] = "all"
    ) -> dict[str, list[PersonCredit]]:
        """Return {'cast': [...], 'crew': [...]} deduplicated and sorted by popularity."""
        path = {"movie": "movie_credits", "tv": "tv_credits", "all": "combined_credits"}[media]
        raw = await self._c.get(f"/person/{person_id}/{path}")
        out: dict[str, list[PersonCredit]] = {}
        for section in ("cast", "crew"):
            seen: set[tuple[str, int]] = set()
            items: list[PersonCredit] = []
            for r in raw.get(section, []):
                if media != "all":
                    r = {**r, "media_type": media}
                if r.get("media_type") not in ("movie", "tv"):
                    continue
                role = r.get("character") if section == "cast" else r.get("job")
                credit = _credit(r, role, r.get("department"))
                key = (credit.media_type, credit.id)
                if section == "crew":
                    # keep one entry per title; merge distinct jobs
                    if key in seen:
                        prev = next(i for i in items if (i.media_type, i.id) == key)
                        if role and prev.role and role not in prev.role:
                            prev.role = f"{prev.role}, {role}"
                        dept = r.get("department")
                        if dept and prev.department and dept not in prev.department:
                            prev.department = f"{prev.department}, {dept}"
                        continue
                elif key in seen:
                    continue
                seen.add(key)
                items.append(credit)
            items.sort(key=lambda c: c.popularity or 0, reverse=True)
            out[section] = items
        return out

    async def images(self, person_id: int, limit: int = 10) -> list[str]:
        raw = await self._c.get(f"/person/{person_id}/images")
        return [u for p in raw.get("profiles", [])[:limit] if (u := image_url(p.get("file_path"), "w185"))]

    async def search(self, query: str, page: int = 1):
        raw = await self._c.get("/search/person", {"query": query, "page": page})
        return to_page(raw, [to_person_summary(r) for r in raw.get("results", [])])

    async def popular(self, page: int = 1) -> Page[Any]:
        raw = await self._c.get("/person/popular", {"page": page})
        return to_page(raw, [to_person_summary(r) for r in raw.get("results", [])])
