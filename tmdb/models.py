"""Pydantic v2 models: trimmed, LLM-friendly shapes + mappers from raw TMDB JSON."""

from __future__ import annotations

from typing import Any, Generic, Literal, Mapping, TypeVar

from pydantic import BaseModel, Field

from config.settings import get_settings

OVERVIEW_MAX = 280

POSTER_SIZES = {"w342", "w500"}
BACKDROP_SIZES = {"w780", "w1280"}
PROFILE_SIZES = {"w185"}


# --------------------------------------------------------------------- images
def image_url(path: str | None, size: str) -> str | None:
    """Build https://image.tmdb.org/t/p/{size}{path}; None when path missing."""
    if not path:
        return None
    return f"{get_settings().tmdb_image_base_url}/{size}{path}"


def poster_url(path: str | None, size: str = "w342") -> str | None:
    return image_url(path, size if size in POSTER_SIZES else "w342")


def backdrop_url(path: str | None, size: str = "w780") -> str | None:
    return image_url(path, size if size in BACKDROP_SIZES else "w780")


def profile_url(path: str | None, size: str = "w185") -> str | None:
    return image_url(path, size if size in PROFILE_SIZES else "w185")


def truncate(text: str | None, limit: int = OVERVIEW_MAX) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def year_of(date: str | None) -> int | None:
    if date and len(date) >= 4 and date[:4].isdigit():
        return int(date[:4])
    return None


# --------------------------------------------------------------------- models
T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    page: int = 1
    total_pages: int = 1
    total_results: int = 0
    results: list[T] = Field(default_factory=list)


class MediaSummary(BaseModel):
    id: int
    media_type: Literal["movie", "tv"]
    title: str
    year: int | None = None
    release_date: str | None = None
    rating: float | None = None
    vote_count: int | None = None
    popularity: float | None = None
    overview: str = ""
    genres: list[str] = Field(default_factory=list)
    poster_url: str | None = None
    backdrop_url: str | None = None


class PersonSummary(BaseModel):
    id: int
    name: str
    known_for_department: str | None = None
    popularity: float | None = None
    profile_url: str | None = None
    known_for: list[str] = Field(default_factory=list)


class MediaDetails(MediaSummary):
    tagline: str | None = None
    runtime: int | None = None  # minutes (movie) / typical episode runtime (tv)
    status: str | None = None
    original_language: str | None = None
    budget: int | None = None
    revenue: int | None = None
    homepage: str | None = None
    number_of_seasons: int | None = None
    number_of_episodes: int | None = None
    seasons: list[dict[str, Any]] = Field(default_factory=list)
    collection: dict[str, Any] | None = None
    directors: list[str] = Field(default_factory=list)
    top_cast: list[str] = Field(default_factory=list)
    trailer_url: str | None = None
    imdb_id: str | None = None


class PersonDetails(PersonSummary):
    biography: str = ""
    birthday: str | None = None
    deathday: str | None = None
    place_of_birth: str | None = None
    gender: int | None = None
    also_known_as: list[str] = Field(default_factory=list)


class CastMember(BaseModel):
    id: int
    name: str
    character: str | None = None
    order: int | None = None
    profile_url: str | None = None


class CrewMember(BaseModel):
    id: int
    name: str
    job: str | None = None
    department: str | None = None
    profile_url: str | None = None


class Credits(BaseModel):
    id: int
    cast: list[CastMember] = Field(default_factory=list)
    crew: list[CrewMember] = Field(default_factory=list)


class Video(BaseModel):
    name: str
    site: str
    type: str
    key: str
    official: bool = False
    url: str | None = None


class Review(BaseModel):
    author: str
    rating: float | None = None
    created_at: str | None = None
    content: str = ""


class PersonCredit(BaseModel):
    id: int
    media_type: Literal["movie", "tv"]
    title: str
    year: int | None = None
    role: str | None = None  # character (cast) or job (crew)
    department: str | None = None
    rating: float | None = None
    vote_count: int | None = None
    popularity: float | None = None
    poster_url: str | None = None


class Genre(BaseModel):
    id: int
    name: str


# -------------------------------------------------------------------- mappers
def _genre_names(raw: Mapping[str, Any], genre_map: Mapping[int, str]) -> list[str]:
    if raw.get("genres"):
        return [g["name"] for g in raw["genres"] if g.get("name")]
    return [genre_map[g] for g in raw.get("genre_ids", []) if g in genre_map]


def to_media_summary(
    raw: Mapping[str, Any],
    media_type: Literal["movie", "tv"],
    genre_map: Mapping[int, str] | None = None,
) -> MediaSummary:
    date = raw.get("release_date") if media_type == "movie" else raw.get("first_air_date")
    title = raw.get("title") if media_type == "movie" else raw.get("name")
    return MediaSummary(
        id=raw["id"],
        media_type=media_type,
        title=title or raw.get("original_title") or raw.get("original_name") or "Untitled",
        year=year_of(date),
        release_date=date or None,
        rating=round(raw["vote_average"], 1) if raw.get("vote_average") is not None else None,
        vote_count=raw.get("vote_count"),
        popularity=round(raw["popularity"], 1) if raw.get("popularity") is not None else None,
        overview=truncate(raw.get("overview")),
        genres=_genre_names(raw, genre_map or {}),
        poster_url=poster_url(raw.get("poster_path")),
        backdrop_url=backdrop_url(raw.get("backdrop_path")),
    )


def to_person_summary(raw: Mapping[str, Any]) -> PersonSummary:
    known = [
        k.get("title") or k.get("name") or ""
        for k in raw.get("known_for", [])
        if k.get("title") or k.get("name")
    ]
    return PersonSummary(
        id=raw["id"],
        name=raw.get("name", ""),
        known_for_department=raw.get("known_for_department"),
        popularity=round(raw["popularity"], 1) if raw.get("popularity") is not None else None,
        profile_url=profile_url(raw.get("profile_path")),
        known_for=known[:5],
    )


def to_page(raw: Mapping[str, Any], results: list[Any]) -> Page[Any]:
    return Page(
        page=raw.get("page", 1),
        total_pages=min(raw.get("total_pages", 1), 500),  # TMDB caps at 500
        total_results=raw.get("total_results", len(results)),
        results=results,
    )


def to_video(raw: Mapping[str, Any]) -> Video:
    site, key = raw.get("site", ""), raw.get("key", "")
    url = None
    if site == "YouTube":
        url = f"https://www.youtube.com/watch?v={key}"
    elif site == "Vimeo":
        url = f"https://vimeo.com/{key}"
    return Video(
        name=raw.get("name", ""),
        site=site,
        type=raw.get("type", ""),
        key=key,
        official=bool(raw.get("official")),
        url=url,
    )
