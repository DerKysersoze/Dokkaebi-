"""P4 LLM gateway (docs/session-capture.md) — pass-through proxy + full call logging.

The upstream is a tiny in-process ASGI app swapped in via the `core.gateway.new_client`
test seam, so every test exercises the real route → auth → job resolution → forward →
log pipeline without touching the network."""

import json

import httpx
import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

UPSTREAM = "http://upstream.test/v1"  # host is inert under ASGITransport; identity uses the netloc
U_HDR = {"X-DokkaebI-Upstream": UPSTREAM}


# ---------------------------------------------------------------- mock upstream

def _sse(chunks: list[dict]) -> str:
    parts = ["data: " + json.dumps(c) for c in chunks]
    parts.append("data: [DONE]")
    return "\n\n".join(parts) + "\n\n"


def _tc_chunk(item: dict) -> dict:
    """One SSE chunk carrying a tool-call delta fragment (built in code — the
    nesting is exactly where hand-written parens go wrong)."""
    return {"choices": [{"index": 0, "delta": {"tool_calls": [item]}}]}


STREAM_CHUNKS = [
    {"id": "chatcmpl-mock", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"role": "assistant"}}]},
    {"choices": [{"index": 0, "delta": {"content": "Here is "}}]},
    {"choices": [{"index": 0, "delta": {"content": "the answer."}}]},
    {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "call_s1", "type": "function", "function": {"name": "search_web"}}]}}]},
    _tc_chunk({"index": 0, "function": {"arguments": '{"qu'}}),          # fragment 1 of the args payload
    _tc_chunk({"index": 0, "function": {"arguments": 'ery": "x"}'}}),       # fragment 2 — joins to valid JSON
    {"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}},
]


def make_upstream(state: dict) -> Starlette:
    async def chat(request):
        state["chat_calls"] += 1
        body = await request.json()
        state["last_headers"] = {k.lower(): v for k, v in request.headers.items()}
        model_ = str(body.get("model") or "")
        if model_ == "broken-model":
            return JSONResponse({"error": {"message": "boom — upstream exploded"}}, status_code=500)
        if body.get("stream"):
            state["last_sse"] = _sse(STREAM_CHUNKS)
            return Response(state["last_sse"], media_type="text/event-stream")
        return JSONResponse(
            {
                "id": "chatcmpl-mock",
                "object": "chat.completion",
                "model": model_ or "mock",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": "Here is the answer.",
                            "tool_calls": [
                                {"id": "call_1", "type": "function", "function": {"name": "search_web", "arguments": '{"query": "dokkaebi gateway"}'}}
                            ],
                        },
                    }
                ],
                "usage": {"prompt_tokens": 42, "completion_tokens": 7, "total_tokens": 49},
            }
        )

    async def models(request):
        state["models_calls"] += 1
        return JSONResponse({"object": "list", "data": [{"id": "mock-model-1"}, {"id": "mock-model-2"}]})

    return Starlette(
        routes=[Route("/v1/chat/completions", chat, methods=["POST"]), Route("/v1/models", models)]
    )


@pytest.fixture()
def upstream(monkeypatch):
    state = {"chat_calls": 0, "models_calls": 0, "last_headers": None}
    app = make_upstream(state)

    def factory(timeout_seconds: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app))

    from core import gateway as gtw_mod

    monkeypatch.setattr(gtw_mod, "new_client", factory)
    return state


BODY = {
    "model": "mock-model-1",
    "messages": [
        {"role": "system", "content": "You are terse."},  # system role: context, not a mirror (v1 scope)
        {"role": "user", "content": "What is the dokkaebi gateway?"},
        {"role": "assistant", "content": "It logs inference."},  # resent history — must dedupe across calls
    ],
}


def gw(client, h: dict, body: dict | None = None, **extra) -> httpx.Response:
    headers = {**U_HDR, **h, **extra}
    return client.post("/v1/chat/completions", json=body or BODY, headers=headers)


def gateway_jobs(client, h: dict) -> list[dict]:
    jobs = client.get("/api/v1/jobs", headers=h).json()["jobs"]
    return [j for j in jobs if (j.get("agent") or {}).get("name") == "llm-gateway"]


# ---------------------------------------------------------------- auth & config

def test_gateway_401_without_token(client, upstream):
    r = client.post("/v1/chat/completions", json=BODY, headers={**U_HDR, "Authorization": "Bearer not-our-key"})
    assert r.status_code == 401
    assert "X-DokkaebI-Token" in r.json()["detail"]
    assert upstream["chat_calls"] == 0

    r2 = client.post("/v1/chat/completions", json=BODY, headers={**U_HDR, **{"X-DokkaebI-Token": "dkb_nope"}})
    assert r2.status_code == 401
    assert upstream["chat_calls"] == 0


def test_gateway_400_when_no_upstream_configured(client, h, upstream, monkeypatch):
    from core.config import settings

    monkeypatch.setattr(settings, "gateway_upstream", "")
    r = client.post("/v1/chat/completions", json=BODY, headers=h)  # no X-DokkaebI-Upstream either
    assert r.status_code == 400
    assert "DOKKAEBI_GATEWAY_UPSTREAM" in r.json()["detail"]
    assert upstream["chat_calls"] == 0, "no network traffic before the config error is loud"


# ---------------------------------------------------------------- pass-through + logging

def test_chat_passthrough_and_idempotent_logging(client, h, upstream):
    r = gw(client, h)
    assert r.status_code == 200
    data = r.json()
    # byte-identical answer: same envelope, model echo, content and tool call
    assert data["id"] == "chatcmpl-mock" and data["model"] == "mock-model-1"
    assert data["choices"][0]["message"]["content"] == "Here is the answer."

    jobs = gateway_jobs(client, h)
    assert len(jobs) == 1, "headerless traffic must land on ONE auto-created inference session"
    job = jobs[0]
    assert job["tokens_in"] == 42 and job["tokens_out"] == 7, "exact usage numbers accumulate on the job (#7 fix)"

    evs = client.get(f"/api/v1/jobs/{job['id']}", headers=h).json()["events"]
    msgs = [(e["type"], e["data"].get("role"), e["text"]) for e in evs if e["type"] == "message"]
    assert ("message", "user", "What is the dokkaebi gateway?") in msgs
    assert ("message", "assistant", "It logs inference.") in msgs, "resent history turn mirrored once"
    assert ("message", "assistant", "Here is the answer.") in msgs, "response turn mirrored"

    tcs = [e for e in evs if e["type"] == "tool_call"]
    assert len(tcs) == 1 and tcs[0]["data"]["tool"] == "search_web"
    assert json.loads(tcs[0]["data"]["arguments"]) == {"query": "dokkaebi gateway"}, "tool payload kept searchable"

    prog = [e for e in evs if (e["data"] or {}).get("gateway_call")]
    assert len(prog) == 1 and prog[0]["data"]["prompt_tokens"] == 42 and prog[0]["text"].startswith("LLM call · mock-model-1")

    # Second round-trip: same body resent → mirrors & tool calls dedupe, but the CALL is real
    # (tokens accumulate again, one more progress line).
    r2 = gw(client, h)
    assert r2.status_code == 200
    evs2 = client.get(f"/api/v1/jobs/{job['id']}", headers=h).json()["events"]
    msgs2 = [e for e in evs2 if e["type"] == "message"]
    tcs2 = [e for e in evs2 if e["type"] == "tool_call"]
    assert len(msgs2) == len([m for m in msgs]), "no duplicate mirrors on resend"
    assert len(tcs2) == 1, "no duplicate tool calls on resend"
    prog2 = [e for e in evs2 if (e["data"] or {}).get("gateway_call")]
    assert len(prog2) == 2 and prog2[1]["data"]["gateway_call"] == 2
    job2 = client.get(f"/api/v1/jobs/{job['id']}", headers=h).json()
    assert job2["tokens_in"] == 84 and job2["tokens_out"] == 14


def test_explicit_job_header_lands_there(client, h, upstream):
    ar = client.post("/api/v1/agents", json={"name": "my-agent"}, headers=h)
    aid = ar.json()["id"]
    jr = client.post("/api/v1/jobs", json={"agent_id": aid, "task": "explicit job"}, headers=h)
    jid = jr.json()["id"]

    r = gw(client, h, **{"X-DokkaebI-Job": jid})
    assert r.status_code == 200
    evs = client.get(f"/api/v1/jobs/{jid}", headers=h).json()["events"]
    assert any((e["data"] or {}).get("gateway_call") for e in evs), "call logged on the named job"
    assert gateway_jobs(client, h) == [], "and no auto session was created"

    # Closed jobs refuse new inference traffic — loudly, before any network call.
    client.post(f"/api/v1/jobs/{jid}/complete", json={}, headers=h)
    calls_before = upstream["chat_calls"]
    r2 = gw(client, h, **{"X-DokkaebI-Job": jid})
    assert r2.status_code == 409
    assert "completed" in r2.json()["detail"]
    assert upstream["chat_calls"] == calls_before


def test_foreign_job_rejected(client, token, h, upstream):
    other = client.post("/api/v1/users", json={"username": "gw-other-" + str(id(token))}).json()
    oh = {"X-DokkaebI-Token": other["token"]}
    ar = client.post("/api/v1/agents", json={"name": "other-agent"}, headers=oh)
    jr = client.post("/api/v1/jobs", json={"agent_id": ar.json()["id"], "task": "not yours"}, headers=oh)

    r = gw(client, h, **{"X-DokkaebI-Job": jr.json()["id"]})
    assert r.status_code == 403
    assert upstream["chat_calls"] == 0


# ---------------------------------------------------------------- streaming

def test_streaming_passthrough_and_logging(client, h, upstream):
    body = {**BODY, "stream": True, "stream_options": {"include_usage": True}}
    r = gw(client, h, body=body)
    assert r.status_code == 200
    assert "text/event-stream" in r.headers.get("content-type", "")
    assert r.text == upstream["last_sse"], "SSE bytes pass through verbatim (chunk for chunk)"

    jobs = gateway_jobs(client, h)
    assert len(jobs) == 1
    evs = client.get(f"/api/v1/jobs/{jobs[0]['id']}", headers=h).json()["events"]
    msgs = [e["text"] for e in evs if e["type"] == "message" and (e["data"].get("role") == "assistant")]
    assert msgs.count("Here is the answer.") == 1, "streamed assistant text reassembled + mirrored once"
    tcs = [e for e in evs if e["type"] == "tool_call"]
    assert len(tcs) == 1 and tcs[0]["data"]["tool"] == "search_web"
    assert json.loads(tcs[0]["data"]["arguments"]) == {"query": "x"}, "streamed tool-call fragments reassembled by index"
    job = client.get(f"/api/v1/jobs/{jobs[0]['id']}", headers=h).json()
    assert job["tokens_in"] == 10 and job["tokens_out"] == 5, "usage captured from the stream's final chunk"


# ---------------------------------------------------------------- failures & catalog

def test_upstream_error_passthrough_and_event(client, h, upstream):
    body = {"model": "broken-model", "messages": [{"role": "user", "content": "hi"}]}
    r = gw(client, h, body=body)
    assert r.status_code == 500 and r.json()["error"]["message"] == "boom — upstream exploded"

    jobs = gateway_jobs(client, h)
    assert len(jobs) == 1, "the session still exists — with an honest error on it"
    evs = client.get(f"/api/v1/jobs/{jobs[0]['id']}", headers=h).json()["events"]
    errs = [e for e in evs if e["type"] == "error" and (e["data"] or {}).get("gateway_error")]
    assert len(errs) == 1 and "HTTP 500" in errs[0]["text"]
    job = client.get(f"/api/v1/jobs/{jobs[0]['id']}", headers=h).json()
    assert job["tokens_in"] == 0, "no tokens claimed for a call that never completed"


def test_models_passthrough(client, h, upstream):
    r = client.get("/v1/models", headers={**U_HDR, **h})
    assert r.status_code == 200 and [d["id"] for d in r.json()["data"]] == ["mock-model-1", "mock-model-2"]
    assert upstream["models_calls"] == 1 and gateway_jobs(client, h) == []


# ---------------------------------------------------------------- header forwarding

def test_upstream_key_forwarded_when_token_header_auths(client, token, h, upstream):
    r = client.post(
        "/v1/chat/completions",
        json=BODY,
        headers={**U_HDR, **h, "Authorization": "Bearer sk-upstream-key"},
    )
    assert r.status_code == 200
    seen = upstream["last_headers"]
    assert seen.get("authorization") == "Bearer sk-upstream-key", "upstream key passes through untouched"
    assert "x-dokkaebI-token" not in seen and "x-dokkaebI-job" not in seen, "dokkaebi headers never cross"


def test_consumed_bearer_not_forwarded(client, token, upstream):
    r = client.post(
        "/v1/chat/completions",
        json=BODY,
        headers={**U_HDR, "Authorization": f"Bearer {token}"},  # workspace PAT as the only credential
    )
    assert r.status_code == 200, "a valid PAT in Authorization authenticates too"
    assert upstream["last_headers"].get("authorization") is None, "consumed for dokkaebi auth — not re-sent upstream"


# ---------------------------------------------------------------- helper unit checks

def test_canonical_args_dedupe_and_truncation():
    from core import gateway as g

    a = g.canonical_args({"a": 1, "b": [2, 3]})
    b = g.canonical_args('{"b": [2, 3], "a": 1}')  # same payload, JSON string form (how resends arrive)
    assert a == b and a != ""

    big = g.canonical_args({"x": "y" * 40_000})
    out, truncated = g.truncate_args(big)
    assert truncated and len(out) <= g.GATEWAY_ARGS_LIMIT + 64


def test_extract_turns_and_stream_accumulator_edges():
    from core import gateway as g

    turns = g.extract_turns(
        [
            {"role": "system", "content": "skip me"},
            {"role": "tool", "content": "skip me too"},
            {"role": "user", "content": [{"type": "text", "text": "keep"}]},  # parts list
            {"role": "assistant", "content": None},
        ]
    )
    assert turns == [("user", "keep")]

    acc = g.StreamAccumulator()
    acc.feed("event: message")                      # protocol noise — ignored
    acc.feed("data: {not json")                     # quirky provider line — skipped, no crash
    acc.feed('data: {"choices":[{"delta":{"content":"A"}}]}')
    acc.feed('data: {"choices":[],"usage":{"prompt_tokens":1,"completion_tokens":2}}')
    acc.feed("data: [DONE]")
    assert acc.text() == "A" and g.usage_counts(acc.usage) == {
        "prompt": 1, "completion": 2, "total": 3,
    }
