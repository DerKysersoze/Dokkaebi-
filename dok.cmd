@echo off
rem ============================================================
rem  Dokkaebi MCP stdio launcher (used by LM Studio MCP client,
rem  Claude Desktop, or any stdio MCP host).
rem
rem  Self-locating: keep this file in the repo root (next to .venv).
rem  Ignores any args passed so it works regardless of how the
rem  client serializes them.
rem
rem  Identity (in priority order — see dokkaebi_mcp/runtime.py):
rem   1. DOKKAEBI_CLIENT_ID + DOKKAEBI_CLIENT_SECRET (agent credential;
rem      short-lived token minted in-process, auto re-minted) — loaded
rem      from mcp-host.env if present (see mcp-host.env.example);
rem   2. DOKKAEBI_TOKEN (an MCP token, dkb_... — dashboard → MCP panel).
rem      Note: a dashboard SESSION token is refused on the MCP surface (401).
rem  The MCP server fails loudly with an actionable error if neither is set.
rem ============================================================
cd /d "%~dp0"
set "PYTHONPATH=%~dp0"

rem Agent credential (Option B): if a local
rem mcp-host.env file exists, load it. It holds DOKKAEBI_CLIENT_ID +
rem DOKKAEBI_CLIENT_SECRET (the long-lived host credential; the short-lived token
rem it mints is cached and auto re-minted in-process). The file is gitignored —
rem never commit credentials.
if exist "mcp-host.env" (
    for /f "usebackq tokens=1,* delims==" %%A in ("mcp-host.env") do set "%%A=%%B"
)

set "DOKKAEBI_DATABASE_URL=sqlite:///./dokkaebi.db"
"%~dp0.venv\Scripts\python.exe" -m dokkaebi_mcp
