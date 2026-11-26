"""Genres, configuration, languages, countries, providers, collections (cached)."""

from __future__ import annotations

import time
from typing import Any, Awaitable, Callable, Literal

from config.settings import get_settings
from tmdb.client import TMDBClient
from tmdb.models import Genre, to_media_summary, truncate


class TTLCache:
    """Tiny in-memory async cache with per-key TTL."""

    def __init__(self, ttl: float) -> None:
        self._ttl = ttl
        self._store: dict[str, tuple[float, Any]] = {}

    async def get_or_set(self, key: str, factory: Callable[[], Awaitable[Any]]) -> Any:
        hit = self._store.get(key)
        now = time.monotonic()
        if hit and now - hit[0] < self._ttl:
            return hit[1]
        value = await factory()
        self._store[key] = (now, value)
        return value

    def clear(self) -> None:
        self._store.clear()


class MiscService:
    def __init__(self, client: TMDBClient, cache_ttl: float | None = None) -> None:
        self._c = client
        self._cache = TTLCache(cache_ttl or get_settings().tmdb_cache_ttl_seconds)

    # ----------------------------------------------------------------- genres
    async def genres(self, kind: Literal["movie", "tv"]) -> list[Genre]:
        async def load() -> list[Genre]:
            data = await self._c.get(f"/genre/{kind}/list")
            return [Genre(**g) for g in data.get("genres", [])]

        return await self._cache.get_or_set(f"genres:{kind}", load)

    async def genre_map(self, kind: Literal["movie", "tv"]) -> dict[int, str]:
        return {g.id: g.name for g in await self.genres(kind)}

    async def resolve_genres(
        self, kind: Literal["movie", "tv"], values: list[str | int] | None
    ) -> list[int]:
        """Accept names ('Sci-Fi', 'science fiction') or ids; return TMDB ids.

        Unknown names raise ValueError listing valid options.
        """
        if not values:
            return []
        genres = await self.genres(kind)
        by_name = {g.name.lower(): g.id for g in genres}
        aliases = {
            "sci-fi": "science fiction",
            "scifi": "science fiction",
            "sci fi": "science fiction",
            "science-fiction": "science fiction",
            "romcom": "romance",
            "animated": "animation",
            "kids": "family",
            "documentaries": "documentary",
            "thrillers": "thriller",
            "comedies": "comedy",
            "dramas": "drama",
            "westerns": "western",
        }
        if kind == "tv":
            aliases.update({"sci-fi": "sci-fi & fantasy", "science fiction": "sci-fi & fantasy",
                            "scifi": "sci-fi & fantasy", "sci fi": "sci-fi & fantasy",
                            "action": "action & adventure", "adventure": "action & adventure",
                            "fantasy": "sci-fi & fantasy"})
        ids: list[int] = []
        for v in values:
            if isinstance(v, int) or (isinstance(v, str) and v.strip().isdigit()):
                ids.append(int(v))
                continue
            key = str(v).strip().lower()
            key = aliases.get(key, key)
            if key in by_name:
                ids.append(by_name[key])
                continue
            partial = [gid for name, gid in by_name.items() if key in name or name in key]
            if len(partial) == 1:
                ids.append(partial[0])
            else:
                valid = ", ".join(sorted(g.name for g in genres))
                raise ValueError(f"Unknown {kind} genre '{v}'. Valid genres: {valid}")
        return list(dict.fromkeys(ids))

    # ----------------------------------------------------------------- config
    async def configuration(self) -> dict[str, Any]:
        return await self._cache.get_or_set(
            "configuration", lambda: self._c.get("/configuration")
        )

    async def languages(self) -> list[dict[str, str]]:
        async def load() -> list[dict[str, str]]:
            return await self._c.get("/configuration/languages")

        return await self._cache.get_or_set("languages", load)

    async def countries(self) -> list[dict[str, str]]:
        async def load() -> list[dict[str, str]]:
            return await self._c.get("/configuration/countries")

        return await self._cache.get_or_set("countries", load)

    # ------------------------------------------------------ providers / colls
    async def movie_watch_providers(
        self, movie_id: int, region: str | None = None
    ) -> dict[str, Any]:
        data = await self._c.get(f"/movie/{movie_id}/watch/providers")
        return self._trim_providers(data, region)

    async def tv_watch_providers(self, tv_id: int, region: str | None = None) -> dict[str, Any]:
        data = await self._c.get(f"/tv/{tv_id}/watch/providers")
        return self._trim_providers(data, region)

    @staticmethod
    def _trim_providers(data: dict[str, Any], region: str | None) -> dict[str, Any]:
        results = data.get("results", {})
        if region:
            results = {region.upper(): results[region.upper()]} if region.upper() in results else {}
        out: dict[str, Any] = {}
        for code, info in results.items():
            out[code] = {
                "link": info.get("link"),
                **{
                    kind: [p["provider_name"] for p in info.get(kind, [])]
                    for kind in ("flatrate", "rent", "buy")
                    if info.get(kind)
                },
            }
        return {"id": data.get("id"), "regions": out}

    async def collection(self, collection_id: int) -> dict[str, Any]:
        raw = await self._c.get(f"/collection/{collection_id}")
        gm = await self.genre_map("movie")
        parts = [to_media_summary(p, "movie", gm).model_dump() for p in raw.get("parts", [])]
        parts.sort(key=lambda p: p.get("release_date") or "9999")
        return {
            "id": raw.get("id"),
            "name": raw.get("name"),
            "overview": truncate(raw.get("overview")),
            "movies": parts,
        }
