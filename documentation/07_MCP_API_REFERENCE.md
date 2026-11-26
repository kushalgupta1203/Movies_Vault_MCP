# 07 · MCP API Reference

Server name: **`moviesvault`**. Endpoint (HTTP): `http://127.0.0.1:8765/mcp`. stdio: `python -m mcp_server --transport stdio`.

## Conventions

- **Envelope.** Success: `{"ok": true, ...}`. Failure: `{"ok": false, "error": {"type": "...", "message": "..."}}`.
- **Error types:** `TMDBNotFound`, `TMDBAuthError`, `TMDBRateLimited`, `TMDBServerError`, `TMDBResponseError`, `InvalidInput`, `InternalError`. Schema violations (for example `movie_id: -5`) come back as an MCP `isError` result.
- **Lists:** `{"ok": true, "page": 1, "total_pages": N (≤500), "total_results": M, "results": [...]}`.
- **`limit`:** cuts the TMDB page (20 items) down to fewer items to save LLM context.
- **Media summary** (list item):
  `id, media_type ("movie"|"tv"), title, year, release_date, rating, vote_count, popularity, overview (≤280 chars), genres [names], poster_url (w342), backdrop_url (w780)`. Null fields are omitted.
- **Ids:** TMDB ids. Use the `search_*` tools to resolve names.

---

## Movies (11)

| Tool | Parameters (default) | Returns |
|---|---|---|
| `search_movies` | `query` str 1–200, `year` int?, `page`=1, `limit`=10 (1–20) | page of media summaries |
| `get_movie_details` | `movie_id` int>0 | media details (see below) |
| `get_popular_movies` | `page`=1, `region` str? (e.g. "US"), `limit`=20 | page |
| `get_top_rated_movies` | same | page |
| `get_upcoming_movies` | same | page |
| `get_now_playing_movies` | same | page |
| `get_movie_credits` | `movie_id`, `cast_limit`=15 (1–50) | `{id, cast:[{id,name,character,order,profile_url}], crew:[{id,name,job,department,profile_url}]}`; crew limited to key jobs (Director, Writer, Screenplay, Producer, Exec Producer, Composer, DoP, Creator), max 20 |
| `get_movie_recommendations` | `movie_id`, `page`=1, `limit`=10 | page |
| `get_similar_movies` | `movie_id`, `page`=1, `limit`=10 | page |
| `get_movie_videos` | `movie_id` | `{movie_id, videos:[{name,site,type,key,official,url}]}`; trailers first, max 10 |
| `get_movie_reviews` | `movie_id`, `page`=1, `limit`=5 | page of `{author, rating, created_at, content (≤600)}` |

**Media details** = summary fields + `tagline, runtime (min), status, original_language, budget, revenue, homepage, collection{id,name}, directors[], top_cast[] (8), trailer_url, imdb_id`, overview up to 1200 chars. TV details add `number_of_seasons, number_of_episodes, seasons[{season_number,name,episode_count,air_date}]`, and `directors` holds the creators.

Example:
```json
// tools/call get_movie_details {"movie_id": 157336}
{"ok": true, "id": 157336, "media_type": "movie", "title": "Interstellar", "year": 2014,
 "rating": 8.5, "vote_count": 42000, "runtime": 169, "genres": ["Adventure","Drama","Science Fiction"],
 "directors": ["Christopher Nolan"], "top_cast": ["Matthew McConaughey", "Anne Hathaway", "..."],
 "trailer_url": "https://www.youtube.com/watch?v=...", "poster_url": "https://image.tmdb.org/t/p/w342/...jpg"}
```

---

## TV (9)

| Tool | Parameters | Returns |
|---|---|---|
| `search_tv_shows` | `query`, `first_air_date_year`?, `page`=1, `limit`=10 | page |
| `get_tv_details` | `tv_id` | media details (TV) |
| `get_popular_tv_shows` | `page`=1, `limit`=20 | page |
| `get_top_rated_tv_shows` | `page`=1, `limit`=20 | page |
| `get_airing_today_tv_shows` | `page`=1, `limit`=20 | page |
| `get_tv_credits` | `tv_id`, `cast_limit`=15 | credits |
| `get_tv_recommendations` | `tv_id`, `page`=1, `limit`=10 | page |
| `get_tv_season_details` | `tv_id`, `season_number` 0–200 | `{tv_id, season_number, name, air_date, overview, poster_url, episodes:[{episode_number,name,air_date,runtime,rating}]}` |
| `get_tv_episode_details` | `tv_id`, `season_number`, `episode_number` ≥1 | `{..., name, air_date, runtime, rating, vote_count, overview, still_url, guest_stars[≤8]}` |

---

## People (4)

| Tool | Parameters | Returns |
|---|---|---|
| `search_people` | `query`, `page`=1, `limit`=5 | page of `{id, name, known_for_department, popularity, profile_url, known_for[≤5 titles]}` |
| `get_person_details` | `person_id` | `{..., biography (≤1500), birthday, deathday, place_of_birth, gender, also_known_as[≤5]}` |
| `get_person_movie_credits` | `person_id`, `role` "cast"\|"crew"\|"all" ("all"), `sort_by` "popularity"\|"rating"\|"year" ("popularity"), `limit`=30 (1–200), `department`? (e.g. "Directing") | `{person_id, cast:[credit], total_cast, crew:[credit], total_crew}` (only the sections selected by `role`) |
| `get_person_tv_credits` | `person_id`, `role`, `sort_by`, `limit`=30 | same shape |

**Credit:** `{id, media_type, title, year, role (character or merged jobs), department (merged), rating, vote_count, popularity, poster_url}`.
- `sort_by="rating"` keeps only titles with **≥50 votes**.
- Crew entries are **one per title**, with jobs and departments merged ("Producer, Writer, Director").
- Director filmography: `role="crew", department="Directing"`.
- Two-actor intersection: call with `role="cast", limit=200` for both and intersect `id`s, or use `discover_movies` with `with_cast`.

---

## Discovery & genres (4)

### `discover_movies(filters: DiscoverFilters, limit=20)` and `discover_tv_shows(filters, limit=20)`

| `filters` field | Type / range | TMDB param (movie) | Notes |
|---|---|---|---|
| `genres` | list[str\|int] | `with_genres` (comma = AND) | **Names accepted**: "Sci-Fi", "science fiction", "Thrillers", ids too |
| `year` | 1870–2100 | `primary_release_year` | TV: `first_air_date_year` |
| `year_from` / `year_to` | 1870–2100 | `primary_release_date.gte/.lte` | `year_from ≤ year_to` |
| `min_rating` | 0–10 | `vote_average.gte` | |
| `min_votes` | ≥0 | `vote_count.gte` | Use ≥300 with rating sorts |
| `language` | e.g. "en-US" | `language` | response language |
| `original_language` | ISO 639-1 | `with_original_language` | "ko", "hi", "ja" |
| `sort_by` | see below | `sort_by` | default `popularity.desc` |
| `min_runtime` / `max_runtime` | minutes | `with_runtime.gte/.lte` | |
| `certification` (+`certification_country`="US") | e.g. "PG-13" | `certification` | movies only |
| `watch_region` | ISO 3166-1 | `watch_region` | |
| `with_watch_providers` | list[int] | pipe-joined (OR) | needs `watch_region` |
| `with_people` / `with_cast` / `with_crew` | list[int] | comma-joined (AND) | movies only |
| `page` | 1–500 | `page` | |

**Movie sorts:** `popularity.*`, `vote_average.*`, `vote_count.*`, `primary_release_date.*`, `revenue.*` (asc/desc).
**TV sorts:** `popularity.*`, `vote_average.*`, `vote_count.*`, `first_air_date.*`.

Example:
```json
// "Top 10 sci-fi movies after 2015"
{"filters": {"genres": ["Science Fiction"], "year_from": 2016,
             "sort_by": "vote_average.desc", "min_votes": 1000}, "limit": 10}
```
Invalid genre:
```json
{"ok": false, "error": {"type": "InvalidInput",
 "message": "Unknown movie genre 'NotAGenre'. Valid genres: Action, Adventure, Animation, ..."}}
```

| Tool | Returns |
|---|---|
| `get_movie_genres` | `{genres:[{id,name}]}` (19 genres) |
| `get_tv_genres` | `{genres:[{id,name}]}` |

---

## Trending (3)

| Tool | Parameters | Returns |
|---|---|---|
| `get_trending_movies` | `time_window` "day"\|"week" ("week"), `page`=1, `limit`=20 | page |
| `get_trending_tv_shows` | same | page |
| `get_trending_people` | same | page of person summaries |

---

## Extra (3)

| Tool | Parameters | Returns |
|---|---|---|
| `search_multi` | `query`, `page`=1, `limit`=10 | mixed page; each item has `media_type` movie/tv/person |
| `get_collection_details` | `collection_id` (from `get_movie_details.collection.id`) | `{id, name, overview, movies:[summary] sorted by release date}` |
| `get_movie_watch_providers` | `movie_id`, `region`="US" (omit for all regions) | `{id, regions:{US:{link, flatrate:[names], rent:[...], buy:[...]}}}`. Data by JustWatch |

---

## Resources (5)

| URI | MIME | Content |
|---|---|---|
| `cinemcp://genres/movie` | application/json | `[{id, name}]` |
| `cinemcp://genres/tv` | application/json | `[{id, name}]` |
| `cinemcp://languages` | application/json | `[{code, name}]` (ISO 639-1, ~187) |
| `cinemcp://api/info` | application/json | provider, base URLs, auth mode (server-side), attribution |
| `cinemcp://capabilities` | application/json | server name, sorted tool names (live), behaviour notes |

## Prompts (4)

| Prompt | Arguments | Produces |
|---|---|---|
| `movie_recommendation_prompt` | `genres`, `min_rating`="7", `year_from`="", `count`="10" | Instructions to use `discover_movies` with names, `min_votes=300`, `vote_average.desc` |
| `movie_comparison_prompt` | `movie_a`, `movie_b` | search both → details both → table → verdict |
| `movie_research_prompt` | `title` | search → details, credits, videos, reviews, providers → summary |
| `actor_filmography_prompt` | `name`, `role`="cast", `top_n`="10" | `search_people` → `get_person_movie_credits(sort_by='rating')` |

---

## Calling from Python (any MCP client)

```python
import asyncio
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main():
    async with streamable_http_client("http://127.0.0.1:8765/mcp") as (read, write, _):
        async with ClientSession(read, write) as s:
            await s.initialize()
            r = await s.call_tool("search_movies", {"query": "Interstellar", "limit": 2})
            print(r.structuredContent)

asyncio.run(main())
```

Or use the project's helper: `MCPClientManager().call_tool(name, args)` (async) or `SyncMCPClient().call(name, args)` (sync).
