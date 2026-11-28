"""OpenAI function-calling bridge for Dokkaebi.

Pulls the tool schemas live from the gateway (GET /api/v1/tools — same single
source of truth the MCP server uses) and executes tool calls over REST. This is
the pattern for any model with tool-calling support (GPT, or open-source
models via Ollama/vLLM) that doesn't speak native MCP.

    python examples/openai_function_calling.py   # prints the OpenAI tools JSON
"""

import json
import os
import sys

import httpx

BASE = os.environ.get("DOKKAEBI_BASE_URL", "http://localhost:8100")
TOKEN = os.environ.get("DOKKAEBI_TOKEN", "")

# Agent-facing tools (user-side review actions stay in the dashboard).
AGENT_TOOLS = [
    "agent_register",
    "job_create",
    "job_log",
    "job_status",
    "job_handoff",
    "job_complete",
    "job_fail",
    "job_list",
    "context_get",
    "context_search",
    "code_propose",
    "code_status",
]

_PATH_MAP = {
    "agent_register": ("POST", "/api/v1/agents"),
    "job_create": ("POST", "/api/v1/jobs"),
    "job_log": ("POST", "/api/v1/jobs/{job_id}/events"),
    "job_status": ("PATCH", "/api/v1/jobs/{job_id}/status"),
    "job_handoff": ("POST", "/api/v1/jobs/{job_id}/handoff"),
    "job_complete": ("POST", "/api/v1/jobs/{job_id}/complete"),
    "job_fail": ("POST", "/api/v1/jobs/{job_id}/fail"),
    "job_list": ("GET", "/api/v1/jobs"),
    "context_get": ("GET", "/api/v1/jobs/{job_id}/context"),
    "context_search": ("POST", "/api/v1/search"),
    "code_propose": ("POST", "/api/v1/jobs/{job_id}/code"),
    "code_status": ("GET", "/api/v1/jobs/{job_id}/code"),
}


def fetch_tools() -> list[dict]:
    r = httpx.get(f"{BASE}/api/v1/tools", timeout=10)
    r.raise_for_status()
    return r.json()


def to_openai_tools(tools: list[dict]) -> list[dict]:
    out = []
    for t in tools:
        if t["name"] not in AGENT_TOOLS:
            continue
        out.append(
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["parameters"],
                },
            }
        )
    return out


def call_tool(name: str, args: dict) -> dict:
    """Execute a tool call against the gateway (used by the agent loop)."""
    method, path = _PATH_MAP[name]
    path = path.format(**args) if "{job_id}" in path else path
    body = {k: v for k, v in args.items() if k != "job_id"}
    if name == "job_list":
        r = httpx.request(method, f"{BASE}{path}", params=body or None, headers={"X-Dokkaebi-Token": TOKEN}, timeout=30)
    else:
        r = httpx.request(method, f"{BASE}{path}", json=body or None, headers={"X-Dokkaebi-Token": TOKEN}, timeout=30)
    if r.status_code >= 400:
        raise RuntimeError(f"{name}: HTTP {r.status_code}: {r.text}")
    return r.json() if r.text else {}


def agent_loop_demo():
    """Minimal chat-completions loop (needs OPENAI_API_KEY)."""
    if not os.environ.get("OPENAI_API_KEY"):
        print("OPENAI_API_KEY not set — showing the tools JSON instead (see __main__).")
        return
    import openai  # type: ignore

    client = openai.OpenAI()
    tools = to_openai_tools(fetch_tools())
    messages = [
        {
            "role": "system",
            "content": (
                "You are a software agent connected to Dokkaebi. Always register yourself, "
                "log progress as you work, and hand off before your context runs out."
            ),
        },
        {"role": "user", "content": "Create a job: 'Migrate the settings parser to TOML' and log a first progress event."},
    ]
    for _ in range(6):
        resp = client.chat.completions.create(model=os.environ.get("DOKKAEBI_MODEL", "gpt-4o-mini"), messages=messages, tools=tools)
        msg = resp.choices[0].message
        if not msg.tool_calls:
            print(msg.content)
            break
        messages.append(msg.model_dump())
        for call in msg.tool_calls:
            args = json.loads(call.function.arguments or "{}")
            result = call_tool(call.function.name, args)
            print(f"→ {call.function.name}({json.dumps(args)[:120]})")
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)[:2000]})


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--loop":
        agent_loop_demo()
    else:
        print(json.dumps(to_openai_tools(fetch_tools()), indent=2))
