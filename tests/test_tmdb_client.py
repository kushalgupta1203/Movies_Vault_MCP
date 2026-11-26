"""TMDBClient: auth, error mapping, retries, sanitizing, param handling."""

from __future__ import annotations

import httpx
import pytest
import respx

from config.logging import redact
from config.settings import Settings
from tmdb.client import (
    TMDBAuthError,
    TMDBClient,
    TMDBNotFound,
    TMDBRateLimited,
    TMDBResponseError,
    TMDBServerError,
)
from tests.conftest import FAKE_TOKEN

BASE = "https://api.themoviedb.org/3"


@pytest.fixture
async def client(settings: Settings):
    async with TMDBClient(settings, backoff_base=0) as c:
        yield c


@respx.mock
async def test_bearer_header_and_base_url(client: TMDBClient) -> None:
    route = respx.get(f"{BASE}/movie/1").mock(return_value=httpx.Response(200, json={"id": 1}))
    assert await client.get("/movie/1") == {"id": 1}
    req = route.calls.last.request
    assert req.headers["Authorization"] == f"Bearer {FAKE_TOKEN}"
    assert req.headers["accept"] == "application/json"


@respx.mock
async def test_params_cleaned(client: TMDBClient) -> None:
    route = respx.get(f"{BASE}/discover/movie").mock(return_value=httpx.Response(200, json={}))
    await client.get("/discover/movie", {"a": None, "with_genres": [28, 878], "include_adult": False, "page": 2})
    q = route.calls.last.request.url.params
    assert "a" not in q
    assert q["with_genres"] == "28,878"
    assert q["include_adult"] == "false"
    assert q["page"] == "2"


@respx.mock
@pytest.mark.parametrize(
    ("status", "exc"),
    [(401, TMDBAuthError), (403, TMDBAuthError), (404, TMDBNotFound), (422, TMDBResponseError)],
)
async def test_non_retryable_errors(client: TMDBClient, status: int, exc: type[Exception]) -> None:
    route = respx.get(f"{BASE}/x").mock(
        return_value=httpx.Response(status, json={"status_message": "nope"})
    )
    with pytest.raises(exc):
        await client.get("/x")
    assert route.call_count == 1  # no retry


@respx.mock
async def test_error_messages_never_contain_token(client: TMDBClient) -> None:
    respx.get(f"{BASE}/x").mock(
        return_value=httpx.Response(401, json={"status_message": f"Bearer {FAKE_TOKEN} invalid"})
    )
    with pytest.raises(TMDBAuthError) as info:
        await client.get("/x")
    assert FAKE_TOKEN not in str(info.value)


@respx.mock
async def test_retry_on_429_honors_retry_after_then_succeeds(client: TMDBClient) -> None:
    route = respx.get(f"{BASE}/x").mock(side_effect=[
        httpx.Response(429, headers={"Retry-After": "0"}),
        httpx.Response(200, json={"ok": 1}),
    ])
    assert await client.get("/x") == {"ok": 1}
    assert route.call_count == 2


@respx.mock
async def test_429_exhausted_raises_rate_limited(client: TMDBClient) -> None:
    respx.get(f"{BASE}/x").mock(return_value=httpx.Response(429, headers={"Retry-After": "0"}))
    with pytest.raises(TMDBRateLimited):
        await client.get("/x")


@respx.mock
async def test_5xx_retried_then_server_error(client: TMDBClient) -> None:
    route = respx.get(f"{BASE}/x").mock(return_value=httpx.Response(503))
    with pytest.raises(TMDBServerError):
        await client.get("/x")
    assert route.call_count == 3  # 1 + TMDB_MAX_RETRIES(2)


@respx.mock
async def test_transport_error_retried(client: TMDBClient) -> None:
    route = respx.get(f"{BASE}/x").mock(side_effect=[
        httpx.ConnectError("reset"), httpx.Response(200, json={"ok": True}),
    ])
    assert await client.get("/x") == {"ok": True}
    assert route.call_count == 2


@respx.mock
async def test_invalid_json(client: TMDBClient) -> None:
    respx.get(f"{BASE}/x").mock(return_value=httpx.Response(200, content=b"<html>"))
    with pytest.raises(TMDBResponseError):
        await client.get("/x")


async def test_missing_token_raises_auth_error() -> None:
    s = Settings(TMDB_API_READ_ACCESS_TOKEN=None)  # type: ignore[call-arg]
    s.tmdb_api_read_access_token = None
    with pytest.raises(TMDBAuthError):
        await TMDBClient(s).open()


def test_redact_patterns() -> None:
    text = ("Authorization: Bearer abc.def-123 key=AIzaSyA1234567890abcdefghijk "
            "url?api_key=secret123&x=1")
    out = redact(text)
    assert "abc.def-123" not in out and "AIzaSy" not in out and "secret123" not in out


def test_settings_repr_hides_secrets(settings: Settings) -> None:
    assert FAKE_TOKEN not in repr(settings)
    assert settings.config_status()["TMDB_API_READ_ACCESS_TOKEN"] is True
