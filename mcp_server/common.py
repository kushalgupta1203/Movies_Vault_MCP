"""Shared helpers for MCP tools: TMDB service access and structured error handling."""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from pydantic import BaseModel, ValidationError

from config.logging import get_logger, redact
from tmdb import TMDBError, TMDBServices

log = get_logger("mcp_server")

_services: TMDBServices | None = None
_lock = asyncio.Lock()


async def get_services() -> TMDBServices:
    """Return the process-wide TMDB services (opened lazily, reused across calls)."""
    global _services
    if _services is None:
        async with _lock:
            if _services is None:
                svc = TMDBServices()
                await svc.client.open()
                _services = svc
    return _services


def set_services(services: TMDBServices | None) -> None:
    """Inject services (used by tests and the server lifespan)."""
    global _services
    _services = services


async def close_services() -> None:
    global _services
    if _services is not None:
        await _services.client.close()
        _services = None


def to_jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", exclude_none=True)
    if isinstance(value, list):
        return [to_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    return value


def error_payload(kind: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"type": kind, "message": redact(message)}}


async def run_tool(
    name: str, fn: Callable[[TMDBServices], Awaitable[Any]]
) -> dict[str, Any]:
    """Execute a tool body; never raise, always return a structured dict."""
    try:
        services = await get_services()
        result = to_jsonable(await fn(services))
        if isinstance(result, dict):
            return {"ok": True, **result}
        return {"ok": True, "results": result}
    except TMDBError as exc:
        log.warning("tool %s failed: %s", name, exc)
        return error_payload(type(exc).__name__, str(exc))
    except (ValueError, ValidationError) as exc:
        return error_payload("InvalidInput", str(exc)[:500])
    except Exception as exc:  # noqa: BLE001 - tools must not crash the server
        log.exception("unexpected error in tool %s", name)
        return error_payload("InternalError", f"{type(exc).__name__} while running {name}")


def limit_page(page: dict[str, Any], limit: int | None) -> dict[str, Any]:
    if limit and isinstance(page.get("results"), list):
        page["results"] = page["results"][:limit]
    return page
