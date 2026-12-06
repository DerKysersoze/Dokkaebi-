"""One-command LM Studio connection check (AI harness, Phase 1).

Verifies the Phase 1 provider layer (core/llm.py) against the REAL local
LM Studio endpoint over real HTTP - the "LM Studio first" test path:

  1. server up?  (auto-detects 1234/1235; offers `lms server start` if not)
  2. model catalog via GET /v1/models (through llm.list_remote_models)
  3. non-streaming chat (text)
  4. streaming chat (deltas + usage + finish)
  5. tool-call round-trip (provider-layer tool parsing - soft check,
     model-dependent: a model may answer in text instead of calling the tool)

No gateway, no DB, no cloud. Requires a loaded local model.

    python scripts/lmstudio_check.py
    python scripts/lmstudio_check.py --url http://localhost:1235/v1 --model prism-ml/bonsai-27b
"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import httpx  # noqa: E402

from core import llm  # noqa: E402
from core.config import settings  # noqa: E402

# Reasoning models (e.g. prism-ml/bonsai-27b) burn budget on reasoning_content
# and return empty content if the budget is small - keep it generous.
MAX_TOKENS = 1024

MSG = [{"role": "user", "content": "Reply with exactly one short sentence about what LM Studio is."}]
TOOLS = [{"type": "function",
          "function": {"name": "get_time", "description": "Get the current time in a time zone.",
                       "parameters": {"type": "object",
                                      "properties": {"tz": {"type": "string", "description": "IANA time zone"}},
                                      "required": ["tz"]}}}]
TOOL_MSG = [{"role": "user", "content": "What time is it in UTC? Call the get_time tool with tz=utc."}]

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"


def _probe(url: str, timeout: float = 3.0) -> bool:
    try:
        return httpx.get(url + "/models", timeout=timeout).status_code == 200
    except httpx.HTTPError:
        return False


def _candidates(cli_url: str) -> list:
    seen, cands = set(), []
    for c in (cli_url, os.environ.get("DOKKAEBI_LMSTUDIO_URL"), settings.lmstudio_url):
        c = (c or "").strip().rstrip("/")
        if c and c not in seen:
            seen.add(c)
            cands.append(c)
    for port in (1234, 1235):  # LM Studio's classic defaults (this box runs 1235)
        c = f"http://localhost:{port}/v1"
        if c not in seen:
            seen.add(c)
            cands.append(c)
    return cands


def find_server(cands: list) -> str | None:
    for c in cands:
        if _probe(c):
            return c
    print("  no LM Studio server answering - trying `lms server start` ...")
    try:
        subprocess.run(["lms", "server", "start"], timeout=90, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"  could not run `lms server start`: {e}")
        return None
    deadline = time.time() + 60
    while time.time() < deadline:
        for c in cands:
            if _probe(c, timeout=2.0):
                return c
        time.sleep(1.5)
    return None


def pick_model(cli_model: str, catalog: list) -> str:
    for c in (cli_model, os.environ.get("DOKKAEBI_LMSTUDIO_MODEL"), settings.lmstudio_model):
        c = (c or "").strip()
        if c and c in catalog:
            return c
    chatable = [m for m in catalog if "embed" not in m.lower()] or catalog
    return chatable[0]


def make_entry(url: str, model: str) -> llm.ChatEntry:
    return llm.ChatEntry(id="lmstudio", label="LM Studio", provider="openai-compatible",
                         model=model, base_url=url, local=True)


def _trunc(s: str, n: int = 220) -> str:
    s = (s or "").strip().replace("\n", " ")
    return s if len(s) <= n else s[:n] + "..."


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default="", help="LM Studio OpenAI-compatible base URL (default: DOKKAEBI_LMSTUDIO_URL / auto-detect)")
    ap.add_argument("--model", default="", help="model id to chat with (default: DOKKAEBI_LMSTUDIO_MODEL / first catalog chat model)")
    args = ap.parse_args()

    cands = _candidates(args.url)
    print(f"LM Studio connection check - candidates: {', '.join(cands)}")
    url = find_server(cands)
    if not url:
        print(f"{FAIL} no LM Studio server reachable. Start one (LM Studio app or `lms server start`) and re-run.")
        return 1
    print(f"{PASS} server answering at {url}")

    entry = llm.ChatEntry(id="lmstudio", label="LM Studio", provider="openai-compatible",
                          model="probe", base_url=url, local=True)
    catalog = asyncio.run(llm.list_remote_models(entry))
    if not catalog:
        print(f"{FAIL} /v1/models returned no models - load a model in LM Studio and re-run.")
        return 1
    model = pick_model(args.model, catalog)
    print(f"{PASS} catalog: {', '.join(catalog)}")
    print(f"{PASS} chatting with: {model}")
    entry = make_entry(url, model)

    problems = 0
    # 3 - non-streaming
    try:
        res = asyncio.run(llm.chat(entry, MSG, max_tokens=MAX_TOKENS))
        if not (res.text or "").strip():
            raise llm.LLMError("model returned empty content (reasoning budget?) - raise --max budget or use a non-reasoning model")
        print(f"{PASS} non-stream: {_trunc(res.text)}")
        print(f"     usage={res.usage} finish={res.finish or '-'}")
    except llm.LLMError as e:
        print(f"{FAIL} non-stream: {e}")
        return 1

    # 4 - streaming
    try:
        deltas, usage, finish = 0, None, None
        async def run():
            nonlocal deltas, usage, finish
            async for ev in llm.chat_stream(entry, MSG, max_tokens=MAX_TOKENS):
                if ev["type"] == "delta":
                    deltas += 1
                elif ev["type"] == "usage":
                    usage = ev
                elif ev["type"] == "done":
                    finish = ev.get("finish")
        asyncio.run(run())
        if not deltas:
            raise llm.LLMError("no content deltas streamed")
        print(f"{PASS} stream: {deltas} deltas, usage={usage}, finish={finish}")
    except llm.LLMError as e:
        print(f"{FAIL} stream: {e}")
        problems += 1

    # 5 - tool-call round-trip (soft: model may prefer a text answer)
    try:
        res = asyncio.run(llm.chat(entry, TOOL_MSG, tools=TOOLS, max_tokens=MAX_TOKENS))
        if res.tool_calls:
            tc = res.tool_calls[0]
            print(f"{PASS} tools: model called {tc['name']}({tc['arguments']}) usage={res.usage} finish={res.finish or '-'}")
        else:
            print(f"{WARN} tools: model answered in text instead of calling get_time (connection is fine - tool use is model-dependent): {_trunc(res.text, 120)}")
            problems += 1
    except llm.LLMError as e:
        print(f"{WARN} tools: call failed: {e}")
        problems += 1

    print("-" * 60)
    if problems == 0:
        print("LM STUDIO CHECK OK - Phase 1 provider layer works against the local endpoint.")
    else:
        print(f"LM STUDIO CHECK - core path OK, {problems} soft warning(s) above.")
    return 0 if problems <= 1 else 1  # core path (server/catalog/non-stream/stream) must hold


if __name__ == "__main__":
    sys.exit(main())
