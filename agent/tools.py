"""Load LangChain tools from the live MCP server (only tools that actually exist)."""

from __future__ import annotations

from langchain_core.tools import BaseTool

from mcp_client import MCPClientManager


async def load_tools(manager: MCPClientManager) -> list[BaseTool]:
    return await manager.langchain_tools()
