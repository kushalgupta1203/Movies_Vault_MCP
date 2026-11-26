"""Single reusable TMDB HTTP client (auth, retries, error mapping, sanitizing)."""

from __future__ import annotations

import asyncio
import email.utils
import random
import time
from types import TracebackType
from typing import Any, Mapping

import httpx

from config.logging import get_logger, redact
from config.settings import Settings, get_settings

log = get_logger(__name__)

_RETRY_STATUSES = {429, 500, 502, 503, 504}


class TMDBError(Exception):
    """Base class. Messages are always sanitized (no URLs with keys, no tokens)."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(redact(message))
        self.status_code = status_code


class TMDBAuthError(TMDBError): ...


class TMDBNotFound(TMDBError): ...


class TMDBRateLimited(TMDBError):
    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message, 429)
        self.retry_after = retry_after


class TMDBServerError(TMDBError): ...


class TMDBResponseError(TMDBError): ...


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        parsed = email.utils.parsedate_to_datetime(value)
        return max(0.0, parsed.timestamp() - time.time()) if parsed else None


def _clean_params(params: Mapping[str, Any] | None) -> dict[str, Any]:
    """Drop None values; render bools as 'true'/'false'; join lists with commas."""
    out: dict[str, Any] = {}
    for key, val in (params or {}).items():
        if val is None:
            continue
        if isinstance(val, bool):
            val = "true" if val else "false"
        elif isinstance(val, (list, tuple, set)):
            val = ",".join(str(v) for v in val)
        out[key] = val
    return out


class TMDBClient:
    """Async context manager wrapping a shared httpx.AsyncClient."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        backoff_base: float = 0.5,
    ) -> None:
        self._settings = settings or get_settings()
        self._transport = transport
        self._backoff_base = backoff_base
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "TMDBClient":
        await self.open()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()

    async def open(self) -> None:
        if self._client is not None:
            return
        token = self._settings.tmdb_api_read_access_token
        if token is None:
            raise TMDBAuthError("TMDB_API_READ_ACCESS_TOKEN is not configured")
        s = self._settings
        self._client = httpx.AsyncClient(
            base_url=s.tmdb_base_url,
            headers={
                "Authorization": f"Bearer {token.get_secret_value()}",
                "accept": "application/json",
            },
            timeout=httpx.Timeout(
                s.tmdb_read_timeout, connect=s.tmdb_connect_timeout
            ),
            transport=self._transport,
        )

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def request(
        self,
        method: str,
        path: str,
        params: Mapping[str, Any] | None = None,
    ) -> Any:
        """Perform a request with retry/backoff; return validated JSON (object or array)."""
        if self._client is None:
            await self.open()
        assert self._client is not None
        clean = _clean_params(params)
        max_retries = self._settings.tmdb_max_retries
        last_error: TMDBError | None = None

        for attempt in range(max_retries + 1):
            delay = min(self._backoff_base * (2**attempt), 8.0) + random.uniform(0, 0.1)
            try:
                resp = await self._client.request(method, path, params=clean)
            except httpx.TransportError as exc:
                # Connection resets are usually transient; retry quickly.
                delay = min(self._backoff_base * 0.5 * (attempt + 1), 2.0)
                last_error = TMDBServerError(
                    f"Network error talking to TMDB ({type(exc).__name__})"
                )
                log.warning("TMDB transport error on %s (attempt %d)", path, attempt + 1)
            else:
                if resp.status_code < 400:
                    return self._parse_json(resp)
                error = self._map_error(resp, path)
                if resp.status_code not in _RETRY_STATUSES:
                    raise error
                last_error = error
                retry_after = _parse_retry_after(resp.headers.get("Retry-After"))
                if retry_after is not None:
                    delay = min(retry_after, 30.0)
                log.warning("TMDB %s on %s (attempt %d)", resp.status_code, path, attempt + 1)
            if attempt < max_retries:
                await asyncio.sleep(delay)

        assert last_error is not None
        raise last_error

    async def get(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        return await self.request("GET", path, params)

    @staticmethod
    def _parse_json(resp: httpx.Response) -> Any:
        try:
            data = resp.json()
        except ValueError as exc:
            raise TMDBResponseError("TMDB returned invalid JSON", resp.status_code) from exc
        if not isinstance(data, (dict, list)):
            raise TMDBResponseError("TMDB returned an unexpected JSON shape", resp.status_code)
        return data

    @staticmethod
    def _map_error(resp: httpx.Response, path: str) -> TMDBError:
        code = resp.status_code
        try:
            detail = str(resp.json().get("status_message", ""))[:200]
        except Exception:  # noqa: BLE001
            detail = ""
        suffix = f": {detail}" if detail else ""
        if code in (401, 403):
            return TMDBAuthError(f"TMDB authentication failed ({code}){suffix}", code)
        if code == 404:
            return TMDBNotFound(f"TMDB resource not found ({path}){suffix}", 404)
        if code == 429:
            return TMDBRateLimited(
                "TMDB rate limit hit", _parse_retry_after(resp.headers.get("Retry-After"))
            )
        if code >= 500:
            return TMDBServerError(f"TMDB server error ({code})", code)
        return TMDBResponseError(f"Unexpected TMDB response ({code}){suffix}", code)
