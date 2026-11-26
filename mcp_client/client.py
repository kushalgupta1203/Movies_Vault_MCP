"""MCP client: persistent session manager, tool discovery, call wrapper, sync bridge.

All MCP I/O runs on ONE background event loop (``AsyncRunner``) so Streamlit's
sync rerun model can call it safely without creating a loop per rerun.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Coroutine
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any, Literal, TypeVar

import httpx
from langchain_core.tools import BaseTool
from langchain_mcp_adapters.tools import convert_mcp_tool_to_langchain_tool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, Tool

from config.logging import get_logger, redact
from config.settings import ROOT_DIR, get_settings

log = get_logger(__name__)
T = TypeVar("T")

Transport = Literal["http", "stdio"]


# --------------------------------------------------------------- sync bridge
class AsyncRunner:
    """A single long-lived event loop on a daemon thread."""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self.loop.run_forever, name="mcp-loop", daemon=True)
        self._thread.start()

    def run(self, coro: Coroutine[Any, Any, T], timeout: float | None = 180) -> T:
        if threading.current_thread() is self._thread:
            raise RuntimeError("AsyncRunner.run called from its own loop thread")
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)


_runner: AsyncRunner | None = None
_runner_lock = threading.Lock()


def get_runner() -> AsyncRunner:
    global _runner
    with _runner_lock:
        if _runner is None:
            _runner = AsyncRunner()
        return _runner


# ------------------------------------------------------------ session proxy
class _SessionProxy:
    """Duck-typed ClientSession given to langchain-mcp-adapters.

    Forwards call_tool to the manager so calls survive reconnects.
    """

    def __init__(self, manager: "MCPClientManager") -> None:
        self._m = manager

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None,
                        **_: Any) -> CallToolResult:
        return await self._m.call_tool_raw(name, arguments or {})


@dataclass
class ToolCallRecord:
    name: str
    args: dict[str, Any]
    status: Literal["success", "error"]
    error: str | None = None
    duration_ms: int = 0


# ---------------------------------------------------------- session manager
class MCPClientManager:
    """Owns one MCP session (Streamable HTTP or stdio) with reconnect on failure."""

    def __init__(self, transport: Transport | None = None, url: str | None = None) -> None:
        s = get_settings()
        self.transport: Transport = transport or s.mcp_transport
        self.url = url or s.mcp_url
        self._session: ClientSession | None = None
        self._owner: asyncio.Task[None] | None = None
        self._stop: asyncio.Event | None = None
        self._ready: asyncio.Future[None] | None = None
        self._lock = asyncio.Lock()
        self.tools: list[Tool] = []
        self._lc_tools: list[BaseTool] | None = None

    # -- lifecycle -------------------------------------------------------
    async def _own_session(self) -> None:
        """Task that enters/exits the transport contexts (anyio needs one task)."""
        assert self._stop is not None and self._ready is not None
        try:
            async with AsyncExitStack() as stack:
                if self.transport == "http":
                    http = await stack.enter_async_context(
                        httpx.AsyncClient(timeout=httpx.Timeout(120, connect=5))
                    )
                    read, write, _ = await stack.enter_async_context(
                        streamable_http_client(self.url, http_client=http)
                    )
                else:
                    params = StdioServerParameters(
                        command=sys.executable,
                        args=["-m", "mcp_server", "--transport", "stdio"],
                        cwd=str(ROOT_DIR),
                        env={**os.environ},
                    )
                    read, write = await stack.enter_async_context(stdio_client(params))
                session = await stack.enter_async_context(ClientSession(read, write))
                await session.initialize()
                self._session = session
                if not self._ready.done():
                    self._ready.set_result(None)
                await self._stop.wait()
        except BaseException as exc:  # noqa: BLE001
            if not self._ready.done():
                self._ready.set_exception(
                    ConnectionError(f"Cannot connect to MCP server ({self.transport}): "
                                    f"{redact(_root_cause(exc))}")
                )
        finally:
            self._session = None

    async def connect(self) -> None:
        async with self._lock:
            if self._session is not None:
                return
            self._stop = asyncio.Event()
            self._ready = asyncio.get_running_loop().create_future()
            self._owner = asyncio.create_task(self._own_session())
            await asyncio.wait_for(asyncio.shield(self._ready), timeout=30)
            self.tools = await self._list_tools()
            log.info("MCP connected via %s; %d tools", self.transport, len(self.tools))

    async def close(self) -> None:
        if self._stop is not None:
            self._stop.set()
        if self._owner is not None:
            try:
                await asyncio.wait_for(self._owner, timeout=5)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                self._owner.cancel()
        self._owner = None
        self._session = None

    async def reconnect(self) -> None:
        await self.close()
        await self.connect()

    @property
    def connected(self) -> bool:
        return self._session is not None

    # -- discovery -------------------------------------------------------
    async def _list_tools(self) -> list[Tool]:
        assert self._session is not None
        tools: list[Tool] = []
        cursor: str | None = None
        while True:
            page = await self._session.list_tools(cursor=cursor)
            tools.extend(page.tools)
            if not page.nextCursor:
                return tools
            cursor = page.nextCursor

    async def tool_names(self) -> list[str]:
        await self.connect()
        return [t.name for t in self.tools]

    async def langchain_tools(self) -> list[BaseTool]:
        """LangChain tools for exactly the tools the server exposes (schemas preserved)."""
        await self.connect()
        if self._lc_tools is None:
            proxy = _SessionProxy(self)
            self._lc_tools = [
                convert_mcp_tool_to_langchain_tool(proxy, t, server_name="moviesvault")  # type: ignore[arg-type]
                for t in self.tools
            ]
        return self._lc_tools

    # -- calls -----------------------------------------------------------
    async def call_tool_raw(self, name: str, args: dict[str, Any]) -> CallToolResult:
        for attempt in (1, 2):
            await self.connect()
            assert self._session is not None
            try:
                return await self._session.call_tool(name, args)
            except (httpx.TransportError, ConnectionError, OSError, RuntimeError) as exc:
                if attempt == 2:
                    raise ConnectionError(f"MCP call failed: {redact(str(exc))}") from None
                log.warning("MCP session error (%s); reconnecting", type(exc).__name__)
                await self.reconnect()
        raise AssertionError("unreachable")

    async def call_tool(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call a tool and return its structured dict ({'ok': bool, ...})."""
        result = await self.call_tool_raw(name, args or {})
        return parse_tool_result(result)

    async def read_resource(self, uri: str) -> Any:
        await self.connect()
        assert self._session is not None
        res = await self._session.read_resource(uri)  # type: ignore[arg-type]
        text = getattr(res.contents[0], "text", "") if res.contents else ""
        return json.loads(text) if text else None

    async def list_prompts(self) -> list[str]:
        await self.connect()
        assert self._session is not None
        return [p.name for p in (await self._session.list_prompts()).prompts]

    async def list_resources(self) -> list[str]:
        await self.connect()
        assert self._session is not None
        return [str(r.uri) for r in (await self._session.list_resources()).resources]


def parse_tool_result(result: CallToolResult) -> dict[str, Any]:
    if result.structuredContent is not None:
        data = result.structuredContent
        # FastMCP wraps non-object returns in {"result": ...}
        if set(data) == {"result"} and isinstance(data["result"], dict):
            return data["result"]
        return dict(data)
    text = "".join(getattr(c, "text", "") for c in result.content)
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {"ok": True, "results": parsed}
    except json.JSONDecodeError:
        return {"ok": not result.isError, "text": text} if not result.isError else \
            {"ok": False, "error": {"type": "ToolError", "message": redact(text)}}


def _root_cause(exc: BaseException) -> str:
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return f"{type(exc).__name__}: {exc}"[:300]


# ------------------------------------------------------- server autostart
def server_is_up(url: str | None = None, timeout: float = 1.5) -> bool:
    """Cheap liveness probe: any HTTP response from the MCP endpoint counts."""
    try:
        httpx.get(url or get_settings().mcp_url, timeout=timeout)
        return True
    except httpx.HTTPError:
        return False


_server_proc: subprocess.Popen[bytes] | None = None


def ensure_http_server(wait_seconds: float = 20) -> bool:
    """Start `python -m mcp_server --transport http` in the background if not running."""
    global _server_proc
    if server_is_up():
        return True
    if _server_proc is None or _server_proc.poll() is not None:
        s = get_settings()
        log.info("Auto-starting MCP server on %s:%s", s.mcp_host, s.mcp_port)
        _server_proc = subprocess.Popen(  # noqa: S603
            [sys.executable, "-m", "mcp_server", "--transport", "http",
             "--host", s.mcp_host, "--port", str(s.mcp_port)],
            cwd=str(ROOT_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if server_is_up():
            return True
        time.sleep(0.4)
    return False


# --------------------------------------------------------- sync facade
class SyncMCPClient:
    """Thread-safe sync facade used by Streamlit pages."""

    def __init__(self, transport: Transport | None = None) -> None:
        self.runner = get_runner()
        self.manager = MCPClientManager(transport)

    def call(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return self.runner.run(self.manager.call_tool(name, args or {}))
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": {"type": type(exc).__name__, "message": redact(str(exc))}}

    def tool_names(self) -> list[str]:
        return self.runner.run(self.manager.tool_names())

    def read_resource(self, uri: str) -> Any:
        return self.runner.run(self.manager.read_resource(uri))

    def list_prompts(self) -> list[str]:
        return self.runner.run(self.manager.list_prompts())

    def list_resources(self) -> list[str]:
        return self.runner.run(self.manager.list_resources())

    def connect(self) -> None:
        self.runner.run(self.manager.connect(), timeout=40)

    @property
    def connected(self) -> bool:
        return self.manager.connected
