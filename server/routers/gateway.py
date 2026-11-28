"""P4 LLM gateway — OpenAI-compatible pass-through with full logging (docs/gateway-proxy.md)."""
import asyncio
import json
import time

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from starlette.responses import StreamingResponse

from core import gateway as gtw
from core import service
from core.config import settings
from core.db import SessionLocal
from server.deps import AuthUser

router = APIRouter()


def _gateway_preflight(request: Request) -> tuple[AuthUser, str, bool]:
    """Auth + upstream target resolution BEFORE any network traffic (401/400 are loud)."""
    token, bearer_consumed = gtw.extract_auth(request.headers)
    if not token:
        raise HTTPException(
            401,
            "missing workspace token — gateway calls need X-DokkaebI-Token "
            "(or Authorization: Bearer <dkb_...>)",
        )
    try:
        with SessionLocal() as db:
            p = service.authenticate(db, token)
            if p.kind == "agent":
                raise service.ServiceError(403, "agent tokens are valid on the MCP surface only")
            uid, uname = p.user.id, p.user.username
    except service.ServiceError as e:
        if e.status == 401 and bearer_consumed:
            raise HTTPException(
                401,
                "the Authorization bearer is not a Dokkaebi workspace token. Gateway calls need "
                "X-DokkaebI-Token; an upstream API key in Authorization passes through untouched",
            ) from None
        raise HTTPException(e.status, e.message) from None
    user = AuthUser(uid, uname)

    base = gtw.upstream_base(request.headers, settings.gateway_upstream)
    if not base:
        raise HTTPException(
            400,
            "no upstream configured — set DOKKAEBI_GATEWAY_UPSTREAM (e.g. http://localhost:11434/v1) "
            "or send an X-DokkaebI-Upstream header",
        )
    return user, base, bearer_consumed

def _gateway_error_event(user: AuthUser, job_id: str, upstream: str, detail: str) -> None:
    """Best-effort error record — observation never breaks the proxy."""
    try:
        with SessionLocal() as db:
            service.gateway_log_error(db, user, job_id, upstream=upstream, detail=detail)
            db.commit()
    except Exception:
        pass

def _gateway_pass_through(r: httpx.Response) -> Response:
    """The upstream's answer byte-for-byte — same status, body and content type."""
    return Response(
        content=r.content,
        status_code=r.status_code,
        media_type=(r.headers.get("content-type") or "application/json"),
    )

async def _gateway_chat_sync(user, job_id: str, base: str, model_: str, body: dict, fwd: dict, url: str, body_bytes: bytes) -> Response:
    """Non-streaming round-trip: forward, log (mirrors + tool calls + exact usage), pass through."""
    client = gtw.new_client(settings.gateway_timeout_seconds)
    try:
        t0 = time.perf_counter()
        try:
            r = await client.post(url, content=body_bytes, headers=fwd)
        except httpx.HTTPError as exc:
            _gateway_error_event(user, job_id, base, f"{exc.__class__.__name__}: {str(exc)[:160]}")
            raise HTTPException(502, "upstream unreachable (check DOKKAEBI_GATEWAY_UPSTREAM)") from None
        dur_ms = int((time.perf_counter() - t0) * 1000)

        if r.status_code >= 400:
            _gateway_error_event(user, job_id, base, "HTTP {c}: ".format(c=r.status_code) + r.content[:200].decode("utf-8", "replace"))
            return _gateway_pass_through(r)

        resp_text, tcs, usage = "", [], None
        try:
            rj = json.loads(r.content)
        except Exception:
            rj = None  # non-JSON upstream answer — pass-through still stands; we just log less
        if isinstance(rj, dict):
            choices = rj.get("choices") or []
            if choices and isinstance(choices[0], dict):
                msg = choices[0].get("message") or {}
                resp_text = gtw.assistant_text(msg)
                tcs = gtw.extract_tool_calls(msg)
            usage = rj.get("usage")
        try:
            with SessionLocal() as db2:
                service.gateway_log_call(
                    db2, user, job_id,
                    model=model_, upstream=base, request_body=body,
                    response_text=resp_text, tool_calls=tcs, usage=usage, duration_ms=dur_ms,
                )
                db2.commit()
        except Exception:
            pass  # observation never breaks delivery
    finally:
        await client.aclose()
    return _gateway_pass_through(r)

async def _gateway_chat_stream(user, job_id: str, base: str, model_: str, body: dict, fwd: dict, url: str, body_bytes: bytes) -> StreamingResponse:
    """SSE pass-through: chunks flow to the caller as they arrive; captured text /
    tool calls / usage are logged once the stream ends (best-effort on disconnect)."""
    client = gtw.new_client(settings.gateway_timeout_seconds)
    t0 = time.perf_counter()
    req = client.build_request("POST", url, content=body_bytes, headers=fwd)
    try:
        upstream_resp = await client.send(req, stream=True)
    except httpx.HTTPError as exc:
        await client.aclose()
        _gateway_error_event(user, job_id, base, f"{exc.__class__.__name__}: {str(exc)[:160]}")
        raise HTTPException(502, "upstream unreachable (check DOKKAEBI_GATEWAY_UPSTREAM)") from None

    if upstream_resp.status_code >= 400:
        err_body = await upstream_resp.aread()
        await upstream_resp.aclose()
        await client.aclose()
        _gateway_error_event(user, job_id, base, "HTTP {c}: ".format(c=upstream_resp.status_code) + err_body[:200].decode("utf-8", "replace"))
        return Response(
            content=err_body,
            status_code=upstream_resp.status_code,
            media_type=(upstream_resp.headers.get("content-type") or "application/json"),
        )

    acc = gtw.StreamAccumulator()

    async def gen():
        try:
            async for line in upstream_resp.aiter_lines():
                acc.feed(line)
                yield line.encode("utf-8") + b"\n"
        finally:
            dur_ms = int((time.perf_counter() - t0) * 1000)

            def _log():
                with SessionLocal() as db3:
                    service.gateway_log_call(
                        db3, user, job_id,
                        model=model_, upstream=base, request_body=body,
                        response_text=acc.text(), tool_calls=acc.tool_calls(), usage=acc.usage,
                        duration_ms=dur_ms,
                    )
                    db3.commit()

            try:
                await asyncio.to_thread(_log)
            except Exception:
                pass  # the caller already has the bytes; a logging failure must not surface
            finally:
                for closer in (upstream_resp.aclose, client.aclose):
                    try:
                        await closer()
                    except Exception:
                        pass

    return StreamingResponse(
        gen(),
        status_code=upstream_resp.status_code,
        media_type=(upstream_resp.headers.get("content-type") or "text/event-stream"),
        headers={"cache-control": "no-cache"},
    )

@router.post("/v1/chat/completions")
async def gateway_chat_completions(request: Request):
    """P4 LLM gateway (docs/session-capture.md) — OpenAI-compatible pass-through with full logging.

    Point the client's base_url here; its payload and API key keep working unchanged.
    dokkaebi forwards to the upstream, returns the answer byte-for-byte, and logs on the job
    named by `X-DokkaebI-Job` (or a stable auto-created inference session when absent):
    conversation mirrors (idempotent across resends), tool calls with their argument payloads,
    one progress line per round-trip carrying the exact usage tokens — accumulated onto the
    job's counters, which is what makes local-inference numbers ground truth."""
    user, base, bearer_consumed = _gateway_preflight(request)

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "body must be JSON (OpenAI chat-completions shape)") from None
    if not isinstance(body, dict):
        raise HTTPException(400, "body must be a JSON object")

    model_ = str(body.get("model") or "")[:128]
    first_user = next((t for r_, t in gtw.extract_turns(body.get("messages")) if r_ == "user"), "")

    try:
        with SessionLocal() as db:
            job_id = service.gateway_resolve_job(
                db, user, request.headers.get("x-dokkaebI-job"), base, model_, first_user
            ).id
            db.commit()  # sessions do NOT auto-commit on context exit
    except service.ServiceError as e:
        raise HTTPException(e.status, e.message) from None

    fwd = gtw.forward_headers(request.headers, bearer_consumed)
    url = f"{base}/chat/completions"
    body_bytes = await request.body()  # forward exact bytes — never re-serialize the payload

    if bool(body.get("stream")):
        return await _gateway_chat_stream(user, job_id, base, model_, body, fwd, url, body_bytes)
    return await _gateway_chat_sync(user, job_id, base, model_, body, fwd, url, body_bytes)

@router.get("/v1/models")
async def gateway_models(request: Request):
    """P4 LLM gateway — the upstream's model catalog, passed through (auth required,
    no job involved — a catalog read is not work)."""
    _user, base, bearer_consumed = _gateway_preflight(request)
    fwd = gtw.forward_headers(request.headers, bearer_consumed)
    client = gtw.new_client(settings.gateway_timeout_seconds)
    try:
        r = await client.get(f"{base}/models", headers=fwd)
    except httpx.HTTPError as exc:
        raise HTTPException(502, "upstream unreachable (check DOKKAEBI_GATEWAY_UPSTREAM)") from None
    finally:
        await client.aclose()
    return _gateway_pass_through(r)
