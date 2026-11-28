"""Run the Dokkaebi MCP server.

  python -m dokkaebi_mcp         # stdio (for Claude Desktop / Claude Code)
  python -m dokkaebi_mcp http    # streamable-HTTP on DOKKAEBI_MCP_HOST:DOKKAEBI_MCP_PORT (default 8101)
"""

import sys

from .server import mcp, tracker


def main() -> None:
    transport = sys.argv[1] if len(sys.argv) > 1 else "stdio"
    if transport == "http":
        transport = "streamable-http"
    if transport not in ("stdio", "streamable-http"):
        raise SystemExit(f"unknown transport: {transport} (use 'stdio' or 'http')")
    tracker.transport = transport  # session log rows record the transport in use
    if transport == "streamable-http":
        from core.config import settings

        mcp.run(transport=transport, host=settings.mcp_host, port=settings.mcp_port)
    else:
        mcp.run(transport=transport)


if __name__ == "__main__":
    main()
