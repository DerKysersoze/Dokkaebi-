"""AI harness routes (docs/ai-harness-plan.md) — the in-product chat surface.

Phase 1: the model registry the picker reads (GET /api/v1/harness/models).
Phase 2: the chat loop (POST /api/v1/harness/chat — SSE) + the chat rail
(GET /api/v1/harness/chats, GET .../chats/{id}, PATCH .../chats/{id} for the
locked mockup's archive/trash/restore actions). Human surface — session-token
auth like every other route; the harness is in-product, not an MCP tool
(plan §1 non-goal).
"""
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from starlette.responses import StreamingResponse

from core import service
from core.db import SessionLocal
from server.deps import AuthUser, user_dep

router = APIRouter()


class ChatRequest(BaseModel):
    chat_key: str | None = Field(
        default=None,
        description="Stable identity of THIS chat (client-generated, e.g. a uuid). "
        "Omit it and the server mints one — it is returned in the first SSE event. "
        "Resend it on every turn to keep the conversation on the same chat.",
    )
    message: str = Field(min_length=1, max_length=8000, description="The user's turn")
    model: str = Field(default="auto", description="'auto' (the fallback chain) or one entry id from GET /api/v1/harness/models")
    project: str | None = Field(
        default=None,
        description="The project attached to this chat (pinned on the chat's meta, "
        "restored per chat). \"\" detaches; null/omitted leaves the pin untouched.",
    )


class ChatStateRequest(BaseModel):
    action: str = Field(description="archive | restore | trash")


def _harness_error(e: service.ServiceError) -> HTTPException:
    return HTTPException(e.status, e.message)


@router.get("/api/v1/harness/models")
def harness_models(user: AuthUser = Depends(user_dep)) -> dict:
    """The provisioned harness model entries (label · model · provider — NEVER
    keys) + the user's `chat_pref` and the `auto` chain order. One read gives
    the picker its options, the 'LM Studio · up' pill its readiness, and the
    composer footnote its read-only scope."""
    with SessionLocal() as db:
        return service.harness_models_view(db, user)


@router.post("/api/v1/harness/chat")
async def harness_chat(payload: ChatRequest, user: AuthUser = Depends(user_dep)) -> StreamingResponse:
    """One user turn of the harness chat — SSE.

    Resolve + mirror happen BEFORE the stream starts, so bad input (400: bad
    chat_key / unknown model) and closed/trashed chats (409) are loud HTTP
    errors with no half-streamed 200. Once streaming, late failures become
    `error` events (the client is already reading).

    Stream events (JSON per `data:` line, terminated by `data: [DONE]`):
    `chat` (the resolved chat id/key — FIRST) · `model` (which provision
    answers) · `delta` (live tokens) · `tool` / `tool_done` (the read-only
    tool chips) · `usage` (exact tokens) · `warn` (soft notes) · `done`.

    The turn is mirrored to the chat job BEFORE the first byte, so a failed
    model call still leaves the exchange on the record (event log = truth)."""
    message = payload.message.strip()
    with SessionLocal() as db:
        try:
            # pre-validate the model pick (a bad id must not create an empty chat)
            if payload.model not in ("", "auto"):
                from core import llm
                from core.settings import admin_value
                models = llm.entries_from_dict(admin_value(db, "chat_models"))
                if payload.model not in models:
                    raise service.ServiceError(
                        400,
                        f"unknown model entry '{payload.model}' — available: {', '.join(models) or 'none'}",
                    )
            job, key = service.harness_resolve_chat(
                db, user, payload.chat_key, message, model_hint=payload.model, project_hint=payload.project
            )
            service.harness_mirror_user(db, user, job, message)
            chat_id = job.id
        except service.ServiceError as e:
            raise _harness_error(e) from None
        db.commit()

    async def gen():
        yield "data: " + json.dumps({"type": "chat", "id": chat_id, "key": key, "title": message[:80]}, default=str) + "\n\n"
        try:
            async for ev in service._stream_turn(user, chat_id=chat_id, message=message, model=payload.model, project_hint=payload.project):
                yield "data: " + json.dumps(ev, default=str) + "\n\n"
        except service.ServiceError as e:
            yield "data: " + json.dumps({"type": "error", "message": e.message}) + "\n\n"
        except Exception as e:  # a broken round must not leave the client hanging
            yield "data: " + json.dumps({"type": "error", "message": f"{e.__class__.__name__}: {str(e)[:200]}"}) + "\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"cache-control": "no-cache", "x-accel-buffering": "no"},
    )


@router.get("/api/v1/harness/chats")
def harness_chats(user: AuthUser = Depends(user_dep)) -> dict:
    """The chat rail in one read (the locked mockup): active chats + the
    collapsible archived group + the trash group below it (each chat carries
    `archived`, `trashed`, `trashed_at`, `delete_in_days` — the 30-day
    countdown the trash chip shows)."""
    with SessionLocal() as db:
        return service.list_chats(db, user)


@router.get("/api/v1/harness/chats/{chat_id}")
def harness_chat_detail(chat_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    """One chat: the thread (turns + tool chips with result previews) + the
    per-round usage lines — reconstructed from the chat job's event log."""
    with SessionLocal() as db:
        try:
            return service.get_chat(db, user, chat_id)
        except service.ServiceError as e:
            raise _harness_error(e) from None


@router.patch("/api/v1/harness/chats/{chat_id}")
def harness_chat_state(chat_id: str, payload: ChatStateRequest, user: AuthUser = Depends(user_dep)) -> dict:
    """Archive / trash / restore one chat (the locked mockup's rail actions).
    Trash starts the 30-day auto-delete (the worker reaper purges it); a
    trashed chat refuses new turns (409 on POST /chat) until restored."""
    with SessionLocal() as db:
        try:
            v = service.set_chat_state(db, user, chat_id, payload.action)
            db.commit()
        except service.ServiceError as e:
            raise _harness_error(e) from None
    return v
