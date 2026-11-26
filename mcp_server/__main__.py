"""Run the MCP server: python -m mcp_server --transport stdio|http [--host H] [--port P]."""

from __future__ import annotations

import argparse

from config.logging import setup_logging
from config.settings import get_settings
from mcp_server.server import build_server


def main() -> None:
    s = get_settings()
    parser = argparse.ArgumentParser(prog="python -m mcp_server", description=__doc__)
    parser.add_argument("--transport", choices=["stdio", "http"], default=s.mcp_transport)
    parser.add_argument("--host", default=s.mcp_host)
    parser.add_argument("--port", type=int, default=s.mcp_port)
    args = parser.parse_args()

    setup_logging()  # logs go to stderr so stdio stays clean
    mcp = build_server(args.host, args.port)
    mcp.run("streamable-http" if args.transport == "http" else "stdio")


if __name__ == "__main__":
    main()
