"""Smoke-test every TMDB endpoint planned for the CineMCP tools.

Run from the project root:
    python scripts/test_tmdb_endpoints.py
    python scripts/test_tmdb_endpoints.py --show-json        # print full responses
    python scripts/test_tmdb_endpoints.py --only search_movies trending_movies
"""

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

BASE_URL = "https://api.themoviedb.org/3"
TMDB_TOKEN = os.getenv("TMDB_API_READ_ACCESS_TOKEN")

# Sample IDs
MOVIE_ID = 157336  # Interstellar
TV_ID = 1396  # Breaking Bad
PERSON_ID = 6193  # Leonardo DiCaprio
ACTION_GENRE_ID = 28


@dataclass
class Endpoint:
    name: str  # planned MCP tool / group name
    category: str
    path: str
    params: dict = field(default_factory=dict)


ENDPOINTS: list[Endpoint] = [
    # Movies
    Endpoint("get_movie_details", "Movies", f"/movie/{MOVIE_ID}"),
    Endpoint("get_movie_details_append", "Movies", f"/movie/{MOVIE_ID}",
             {"append_to_response": "videos,credits,images"}),
    Endpoint("get_popular_movies", "Movies", "/movie/popular"),
    Endpoint("get_top_rated_movies", "Movies", "/movie/top_rated"),
    Endpoint("get_upcoming_movies", "Movies", "/movie/upcoming"),
    Endpoint("get_now_playing_movies", "Movies", "/movie/now_playing"),
    # TV
    Endpoint("get_tv_details", "TV Shows", f"/tv/{TV_ID}"),
    Endpoint("get_popular_tv", "TV Shows", "/tv/popular"),
    Endpoint("get_airing_today_tv", "TV Shows", "/tv/airing_today"),
    Endpoint("get_top_rated_tv", "TV Shows", "/tv/top_rated"),
    # People
    Endpoint("get_person_details", "People", f"/person/{PERSON_ID}"),
    Endpoint("get_person_credits", "People", f"/person/{PERSON_ID}/combined_credits"),
    # Search
    Endpoint("search_movies", "Search", "/search/movie", {"query": "Interstellar"}),
    Endpoint("search_tv_shows", "Search", "/search/tv", {"query": "Breaking Bad"}),
    Endpoint("search_person", "Search", "/search/person", {"query": "Leonardo DiCaprio"}),
    Endpoint("search_multi", "Search", "/search/multi", {"query": "Nolan"}),
    # Discover
    Endpoint("discover_movies", "Discover", "/discover/movie",
             {"with_genres": ACTION_GENRE_ID, "sort_by": "vote_average.desc",
              "vote_count.gte": 500}),
    Endpoint("discover_tv", "Discover", "/discover/tv", {"sort_by": "popularity.desc"}),
    # Trending
    Endpoint("trending_movies", "Trending", "/trending/movie/week"),
    Endpoint("trending_tv", "Trending", "/trending/tv/week"),
    Endpoint("trending_people", "Trending", "/trending/person/week"),
    # Genres
    Endpoint("movie_genres", "Genres", "/genre/movie/list"),
    Endpoint("tv_genres", "Genres", "/genre/tv/list"),
    # Credits / Videos / Reviews
    Endpoint("get_movie_credits", "Credits", f"/movie/{MOVIE_ID}/credits"),
    Endpoint("get_movie_trailers", "Videos", f"/movie/{MOVIE_ID}/videos"),
    Endpoint("get_movie_reviews", "Reviews", f"/movie/{MOVIE_ID}/reviews"),
    # Recommendations
    Endpoint("get_movie_recommendations", "Recommendations",
             f"/movie/{MOVIE_ID}/recommendations"),
    Endpoint("get_similar_movies", "Recommendations", f"/movie/{MOVIE_ID}/similar"),
    # Watch providers
    Endpoint("get_movie_watch_providers", "Watch Providers",
             f"/movie/{MOVIE_ID}/watch/providers"),
    Endpoint("get_tv_watch_providers", "Watch Providers", f"/tv/{TV_ID}/watch/providers"),
    # Collections
    Endpoint("get_collection", "Collections", "/collection/10"),  # Star Wars
    # Configuration
    Endpoint("configuration", "Configuration", "/configuration"),
    Endpoint("languages", "Configuration", "/configuration/languages"),
    Endpoint("countries", "Configuration", "/configuration/countries"),
]


def summarize(data) -> str:
    if isinstance(data, dict):
        if "results" in data:
            return f"results={len(data['results'])}, total={data.get('total_results', '?')}"
        if "genres" in data and len(data) == 1:
            return f"genres={len(data['genres'])}"
        return f"keys={list(data)[:6]}"
    if isinstance(data, list):
        return f"items={len(data)}"
    return type(data).__name__


def main() -> int:
    parser = argparse.ArgumentParser(description="Test TMDB endpoints")
    parser.add_argument("--show-json", action="store_true", help="print full JSON")
    parser.add_argument("--only", nargs="*", help="run only these endpoint names")
    args = parser.parse_args()

    if not TMDB_TOKEN:
        print("TMDB_API_READ_ACCESS_TOKEN not found in .env", file=sys.stderr)
        return 1

    headers = {"Authorization": f"Bearer {TMDB_TOKEN}", "accept": "application/json"}
    selected = [e for e in ENDPOINTS if not args.only or e.name in args.only]
    failures = 0
    current_category = None

    with httpx.Client(base_url=BASE_URL, headers=headers, timeout=15.0) as client:
        for ep in selected:
            if ep.category != current_category:
                current_category = ep.category
                print(f"\n=== {current_category} ===")
            try:
                resp = client.get(ep.path, params=ep.params)
                ok = resp.status_code == 200
                detail = summarize(resp.json()) if ok else resp.text[:200]
                print(f"[{'OK' if ok else 'FAIL'}] {ep.name:<28} {resp.status_code} "
                      f"GET {ep.path} -> {detail}")
                if ok and args.show_json:
                    print(json.dumps(resp.json(), indent=2)[:3000])
                failures += not ok
            except httpx.HTTPError as exc:
                print(f"[FAIL] {ep.name:<28} {ep.path} -> {exc}")
                failures += 1

    print(f"\n{len(selected) - failures}/{len(selected)} endpoints passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
