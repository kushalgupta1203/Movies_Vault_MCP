"""Smoke test of the TMDB service layer (real network). Run from project root:

    python scripts/smoke_tmdb.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tmdb import DiscoverFilters, TMDBError, TMDBServices  # noqa: E402


async def main() -> int:
    failures = 0
    async with TMDBServices() as t:
        checks = {
            "genres(movie)": lambda: t.misc.genres("movie"),
            "search movie 'Interstellar'": lambda: t.search.movies("Interstellar"),
            "movie details 157336": lambda: t.movies.details(157336),
            "movie credits": lambda: t.movies.credits_for(157336),
            "popular movies": lambda: t.movies.popular(),
            "tv details 1396": lambda: t.tv.details(1396),
            "tv season": lambda: t.tv.season(1396, 1),
            "person 525 (Nolan)": lambda: t.people.details(525),
            "person credits": lambda: t.people.combined_credits(525),
            "discover sci-fi >=2015": lambda: t.discover.movies(
                DiscoverFilters(genres=["Sci-Fi"], year_from=2015, sort_by="vote_average.desc", min_votes=500)
            ),
            "trending tv": lambda: t.trending.tv(),
            "watch providers": lambda: t.misc.movie_watch_providers(157336, "US"),
            "collection 10": lambda: t.misc.collection(10),
            "languages": lambda: t.misc.languages(),
        }
        for name, fn in checks.items():
            try:
                res = await fn()
                items = getattr(res, "results", res)
                size = len(items) if isinstance(items, (list, dict)) else 1
                print(f"[OK]   {name} (items={size})")
            except TMDBError as exc:
                failures += 1
                print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
    print(f"{len(checks) - failures}/{len(checks)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
