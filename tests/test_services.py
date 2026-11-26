"""Service layer: mapping, genre resolution, caching, discover params, credits."""

from __future__ import annotations

import pytest

from tmdb import DiscoverFilters, TMDBServices
from tmdb.models import OVERVIEW_MAX, backdrop_url, image_url, poster_url, profile_url
from tests.conftest import Recorder


def test_image_helpers() -> None:
    assert image_url(None, "w342") is None
    assert poster_url("/a.jpg") == "https://image.tmdb.org/t/p/w342/a.jpg"
    assert poster_url("/a.jpg", "w500").endswith("/w500/a.jpg")
    assert poster_url("/a.jpg", "original").endswith("/w342/a.jpg")  # invalid size -> default
    assert backdrop_url("/b.jpg", "w1280").endswith("/w1280/b.jpg")
    assert profile_url("/c.jpg").endswith("/w185/c.jpg")


async def test_search_maps_trimmed_summary(services: TMDBServices) -> None:
    page = await services.search.movies("Interstellar")
    assert page.page == 1 and page.total_pages == 3
    first = page.results[0]
    assert first.title == "Interstellar" and first.year == 2014
    assert first.genres == ["Science Fiction"]
    assert len(first.overview) <= OVERVIEW_MAX
    assert first.poster_url and first.backdrop_url is None


async def test_genres_cached(services: TMDBServices, recorder: Recorder) -> None:
    await services.misc.genres("movie")
    await services.misc.genres("movie")
    await services.search.movies("x")
    assert len(recorder.calls_to("/3/genre/movie/list")) == 1


@pytest.mark.parametrize(
    ("values", "expected"),
    [(["Sci-Fi"], [878]), (["science fiction", "thriller"], [878, 53]), ([28, "18"], [28, 18]),
     (["Thrillers"], [53])],
)
async def test_resolve_movie_genres(services: TMDBServices, values: list, expected: list[int]) -> None:
    assert await services.misc.resolve_genres("movie", values) == expected


async def test_resolve_tv_genre_alias(services: TMDBServices) -> None:
    assert await services.misc.resolve_genres("tv", ["sci-fi"]) == [10765]


async def test_unknown_genre_lists_valid(services: TMDBServices) -> None:
    with pytest.raises(ValueError, match="Valid genres"):
        await services.misc.resolve_genres("movie", ["Nonexistent"])


async def test_discover_builds_params(services: TMDBServices, recorder: Recorder) -> None:
    await services.discover.movies(DiscoverFilters(
        genres=["Sci-Fi"], year_from=2016, min_rating=7, min_votes=300,
        sort_by="vote_average.desc", with_cast=[6193, 2524],
    ))
    q = recorder.calls_to("/3/discover/movie")[-1].url.params
    assert q["with_genres"] == "878"
    assert q["primary_release_date.gte"] == "2016-01-01"
    assert q["vote_average.gte"] == "7.0" or q["vote_average.gte"] == "7"
    assert q["vote_count.gte"] == "300"
    assert q["with_cast"] == "6193,2524"
    assert q["sort_by"] == "vote_average.desc"


def test_discover_filters_validation() -> None:
    with pytest.raises(ValueError):
        DiscoverFilters(year_from=2020, year_to=2010)


async def test_discover_rejects_bad_sort(services: TMDBServices) -> None:
    with pytest.raises(ValueError):
        await services.discover.movies(DiscoverFilters(sort_by="title.asc"))


async def test_movie_details_append_to_response(services: TMDBServices, recorder: Recorder) -> None:
    d = await services.movies.details(157336)
    assert recorder.calls_to("/3/movie/157336")[-1].url.params["append_to_response"] == "credits,videos"
    assert d.runtime == 169 and d.directors == ["Christopher Nolan"]
    assert d.top_cast == ["Matthew McConaughey"]
    assert d.trailer_url == "https://www.youtube.com/watch?v=zSWdZVtXT7E"


async def test_crew_credits_merge_jobs_and_departments(services: TMDBServices) -> None:
    credits = await services.people.combined_credits(525, "movie")
    inter = next(c for c in credits["crew"] if c.id == 157336)
    assert inter.role == "Writer, Director"
    assert inter.department == "Writing, Directing"
    assert len([c for c in credits["crew"] if c.id == 157336]) == 1
