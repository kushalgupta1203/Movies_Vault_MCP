"""FastMCP server definition wrapping the TMDB service layer."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.fastmcp import FastMCP

from config.settings import get_settings
from mcp_server import prompts, resources, tools
from mcp_server.common import close_services, get_services, log

INSTRUCTIONS = (
    "MoviesVault MCP: search and discover movies, TV shows and people via TMDB. "
    "Use search_* tools to resolve names to ids, then detail/credit tools. "
    "Genre filters accept names. Errors come back as {ok:false,error:{...}}."
)


@asynccontextmanager
async def lifespan(_: FastMCP) -> AsyncIterator[None]:
    try:
        await get_services()
    except Exception as exc:  # noqa: BLE001 - start anyway; tools report errors
        log.warning("TMDB services not ready at startup: %s", exc)
    try:
        yield
    finally:
        await close_services()


def build_server(host: str | None = None, port: int | None = None) -> FastMCP:
    s = get_settings()
    mcp = FastMCP(
        "moviesvault",
        instructions=INSTRUCTIONS,
        host=host or s.mcp_host,
        port=port or s.mcp_port,
        log_level=s.log_level.upper(),  # type: ignore[arg-type]
        lifespan=lifespan,
    )
    tools.register_all(mcp)
    resources.register_all(mcp)
    prompts.register_all(mcp)
    return mcp
