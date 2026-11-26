"""Tool registration."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from mcp_server.tools import (
    discovery_tools,
    misc_tools,
    movie_tools,
    people_tools,
    search_tools,
    trending_tools,
    tv_tools,
)


def register_all(mcp: FastMCP) -> None:
    for module in (movie_tools, tv_tools, people_tools, search_tools,
                   discovery_tools, trending_tools, misc_tools):
        module.register(mcp)
