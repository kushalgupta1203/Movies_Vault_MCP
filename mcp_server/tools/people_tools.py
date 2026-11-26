"""People tools."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from mcp_server.common import limit_page, run_tool, to_jsonable

PersonId = Annotated[int, Field(gt=0, description="TMDB person id (use search_people to find it).")]
Role = Annotated[
    Literal["cast", "crew", "all"],
    Field(description="'cast' = acting roles, 'crew' = directing/writing/etc., 'all' = both."),
]
SortBy = Annotated[
    Literal["popularity", "rating", "year"],
    Field(description="Sort credits by popularity, rating (vote_average, min 50 votes) or year desc."),
]


def _shape(credits: dict[str, list[Any]], role: str, sort_by: str, limit: int,
           department: str | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for section in ("cast", "crew"):
        if role not in (section, "all"):
            continue
        items = [c.model_dump(mode="json", exclude_none=True) for c in credits.get(section, [])]
        if department and section == "crew":
            d = department.lower()
            if d == "director":
                d = "directing"
            items = [c for c in items if d in (c.get("department") or "").lower()
                     or d in (c.get("role") or "").lower()]
        if sort_by == "rating":
            items = [c for c in items if (c.get("vote_count") or 0) >= 50]
            items.sort(key=lambda c: c.get("rating") or 0, reverse=True)
        elif sort_by == "year":
            items.sort(key=lambda c: c.get("year") or 0, reverse=True)
        out[section] = items[:limit]
        out[f"total_{section}"] = len(credits.get(section, []))
    return out


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def search_people(
        query: Annotated[str, Field(min_length=1, max_length=200, description="Person name.")],
        page: Annotated[int, Field(ge=1, le=500)] = 1,
        limit: Annotated[int, Field(ge=1, le=20)] = 5,
    ) -> dict[str, Any]:
        """Find actors, directors and other people by name. Returns ids and known-for titles."""
        async def body(s):
            return limit_page(to_jsonable(await s.people.search(query, page)), limit)
        return await run_tool("search_people", body)

    @mcp.tool()
    async def get_person_details(person_id: PersonId) -> dict[str, Any]:
        """Biography, birthday, place of birth, known-for department, profile image."""
        return await run_tool("get_person_details", lambda s: s.people.details(person_id))

    @mcp.tool()
    async def get_person_movie_credits(
        person_id: PersonId,
        role: Role = "all",
        sort_by: SortBy = "popularity",
        limit: Annotated[int, Field(ge=1, le=200)] = 30,
        department: Annotated[str | None, Field(description="Crew filter, e.g. 'Directing', 'Writing'.")] = None,
    ) -> dict[str, Any]:
        """A person's MOVIE filmography. Use role='crew', department='Directing' for a director's
        films; role='cast' for acting roles. To find films two actors share, call this for both
        (role='cast', limit=200) and intersect ids, or use discover_movies with with_cast."""
        async def body(s):
            credits = await s.people.combined_credits(person_id, "movie")
            return {"person_id": person_id, **_shape(credits, role, sort_by, limit, department)}
        return await run_tool("get_person_movie_credits", body)

    @mcp.tool()
    async def get_person_tv_credits(
        person_id: PersonId,
        role: Role = "all",
        sort_by: SortBy = "popularity",
        limit: Annotated[int, Field(ge=1, le=200)] = 30,
    ) -> dict[str, Any]:
        """A person's TV credits (cast and crew)."""
        async def body(s):
            credits = await s.people.combined_credits(person_id, "tv")
            return {"person_id": person_id, **_shape(credits, role, sort_by, limit, None)}
        return await run_tool("get_person_tv_credits", body)
