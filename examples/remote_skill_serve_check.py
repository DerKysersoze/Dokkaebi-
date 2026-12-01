#!/usr/bin/env python3
"""Remote (streamable-HTTP) end-to-end check of the server-served protocol MD.
(docs/skill-serving-plan.md)

Proves, over the wire, against a RUNNING `python -m dokkaebi_mcp http` server:
  1. initialize  → serverInfo.instructions bootstrap names get_skill_md
  2. tools/list  → get_skill_md is registered
  3. call get_skill_md            → full MD + provenance (version/revision/source)
  4. read dokkaebi://skill.md     → full MD text (resource tier)
  5. read dokkaebi://skill/version → JSON provenance
  6. Compliance contract over the wire (the corrective-rejection loop):
       - job_create with malformed unique_id  → 422 + regex hint
       - zero-work job_complete               → 409 + no_log hint
       - then job_log + job_complete          → success
  7. auth boundary: no token → 401 (checked separately, see usage)

Usage:
    # server must be running:  python -m dokkaebi_mcp http
    export DOKKAEBI_MCP_TOKEN=<mcp token from the dashboard MCP panel>
    python examples/remote_skill_serve_check.py [url]
    # default url: http://localhost:8101/mcp
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import string
import sys

from mcp import ClientSession

try:
    import httpx2 as httpx  # SDK 2.x client shim
except ImportError:  # pragma: no cover
    import httpx  # type: ignore

from mcp.client.streamable_http import streamable_http_client

URL = os.environ.get("DOKKAEBI_MCP_URL", sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8101/mcp")
TOKEN = os.environ.get("DOKKAEBI_MCP_TOKEN", "")

ALNUM = string.ascii_letters + string.digits
VALID_ID = "".join(secrets.choice(ALNUM) for _ in range(5)) + "#" + "".join(secrets.choice(ALNUM) for _ in range(10))

RESULTS: list[tuple[bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    RESULTS.append((cond, name))
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  — {detail}" if detail and not cond else ""))


def is_error_result(result, txt: str) -> bool:
    """SDK 2.x surfaces some server-side tool errors as content text prefixed
    'Error executing tool …' without setting isError — detect both shapes."""
    return bool(getattr(result, "isError", False)) or txt.lstrip().startswith("Error executing tool")


def text_of(result) -> str:
    """Flatten a tool result (.content) / resource result (.contents) to text."""
    out = []
    for c in (getattr(result, "content", None) or getattr(result, "contents", None) or []):
        t = getattr(c, "text", None)
        if t is None:
            t = getattr(c, "content", None)  # resource: str | bytes
        if isinstance(t, bytes):
            t = t.decode("utf-8", "replace")
        if t is not None:
            out.append(t)
    return "\n".join(out)


async def main() -> int:
    if not TOKEN:
        print("set DOKKAEBI_MCP_TOKEN (an MCP-surface token) first")
        return 2

    client = httpx.AsyncClient(
        headers={"Authorization": f"Bearer {TOKEN}"},
        timeout=30,
    )
    async with streamable_http_client(URL, http_client=client) as streams:
        # SDK 2.x yields (read, write); older SDKs yielded a third session-id — take the first two.
        parts = list(streams)
        async with ClientSession(parts[0], parts[1]) as s:
            # 1 — bootstrap instructions (the connect-time rules pointer)
            init = await s.initialize()
            info = init.server_info if hasattr(init, "server_info") else init.serverInfo
            # SDK 2.x carries `instructions` at the top level; older SDKs nest it in serverInfo.
            instr = getattr(init, "instructions", None) or getattr(info, "instructions", None) or ""
            print(f"server: {info.name} {getattr(info, 'version', '')}")
            check("initialize.instructions names get_skill_md", "get_skill_md" in instr, instr[:200])
            check("initialize.instructions names the resource", "dokkaebi://skill.md" in instr, instr[:200])
            check("bootstrap is short (< 200 words)", len(instr.split()) < 200, f"{len(instr.split())} words")

            # 2 — tool surface
            tools = await s.list_tools()
            names = {t.name for t in tools.tools}
            check("tools/list includes get_skill_md", "get_skill_md" in names, str(names))

            # 3 — tool: get_skill_md
            r = await s.call_tool("get_skill_md", {})
            body = text_of(r)
            try:
                view = json.loads(body)
            except json.JSONDecodeError:
                view = {}
            content = view.get("content", "")
            check("get_skill_md returns provenance", view.get("version") and view.get("source") in ("db", "file"), body[:200])
            check("get_skill_md content has the protocol", "Dokkaebi Reporting" in content)
            check("get_skill_md content has the Compliance contract", "Compliance contract" in content)
            print(f"      (version={view.get('version')!r} revision={view.get('revision')} source={view.get('source')!r} size={view.get('size')})")

            # 4 — resource: full MD
            res = await s.read_resource("dokkaebi://skill.md")
            md = text_of(res)
            check("resource dokkaebi://skill.md serves the MD", "Compliance contract" in md and len(md) > 2000, f"{len(md)} chars")

            # 5 — resource: version
            vres = await s.read_resource("dokkaebi://skill/version")
            vbody = text_of(vres)
            vview = json.loads(vbody)
            check("resource dokkaebi://skill/version is JSON", "version" in vview and "source" in vview, vbody[:200])
            check("version resource matches tool provenance", vview.get("version") == view.get("version") and vview.get("source") == view.get("source"), vbody[:200])

            # 6 — Compliance contract over the wire (the corrective-rejection loop)
            ar = await s.call_tool("agent_register", {"name": "remote-mcptest", "provider": "test", "model": "e2e"})
            agent_id = json.loads(text_of(ar))["agent_id"]

            bad = await s.call_tool("job_create", {"agent_id": agent_id, "task": "remote e2e", "meta": {"unique_id": "bad-id"}})
            btxt = text_of(bad)
            check("malformed unique_id rejected", is_error_result(bad, btxt), btxt[:200])
            check("422 hint carries the ID format", "422" in btxt and "alphanumerics" in btxt, btxt[:300])

            good = await s.call_tool("job_create", {"agent_id": agent_id, "task": "remote e2e", "tags": [f"dokkaebi-session:{VALID_ID}"], "meta": {"unique_id": VALID_ID}})
            job_id = json.loads(text_of(good))["job_id"]
            check("valid unique_id accepted", bool(job_id), text_of(good)[:200])

            zero = await s.call_tool("job_complete", {"job_id": job_id, "summary_note": "try closing with no work"})
            ztxt = text_of(zero)
            check("zero-work job_complete rejected", is_error_result(zero, ztxt), ztxt[:200])
            check("409 hint names the no_log escape hatch", "409" in ztxt and "no_log" in ztxt, ztxt[:300])

            await s.call_tool("job_log", {"job_id": job_id, "type": "progress", "text": "remote e2e: verified skill serving over HTTP"})
            done = await s.call_tool("job_complete", {"job_id": job_id, "summary_note": f"remote e2e done — session {VALID_ID}"})
            dbody = text_of(done)
            check("logged job completes", "completed" in dbody and not is_error_result(done, dbody), dbody[:200])

    print()
    failed = [n for ok, n in RESULTS if not ok]
    print(f"{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    if failed:
        print("failed:", *failed, sep="\n  - ")
        return 1
    print("REMOTE SKILL SERVE: OK")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
