"""Live WebSocket feed — event-driven wakeup + ~5 s safety net (Phase 1d)."""
import asyncio

from fastapi import APIRouter, WebSocket
from sqlalchemy import select

from core import models as m
from core import service
from core.db import SessionLocal

router = APIRouter()


_clients: dict[WebSocket, tuple[int, asyncio.Event]] = {}  # ws -> (user_id, wakeup event)

_main_loop: asyncio.AbstractEventLoop | None = None

_wakeup_pending: set[int] = set()

def _ws_client_count() -> int:
    return len(_clients)

def _do_wake(user_id: int) -> None:
    """Runs on the main loop — sets each matching client's wakeup event."""
    _wakeup_pending.discard(user_id)
    for ws, (uid, ev) in list(_clients.items()):
        if uid == user_id:
            ev.set()

def _wake(user_id: int) -> None:
    """Called from sync REST endpoints (threadpool threads) — schedules a wakeup on the main loop."""
    if not _clients or user_id in _wakeup_pending:
        return
    _wakeup_pending.add(user_id)
    try:
        assert _main_loop is not None
        _main_loop.call_soon_threadsafe(_do_wake, user_id)
    except RuntimeError:
        _wakeup_pending.discard(user_id)  # loop closed — clients are gone anyway

@router.websocket("/ws")
async def ws_feed(ws: WebSocket, token: str = "") -> None:
    if not token:
        await ws.close(code=4401)
        return
    try:
        with SessionLocal() as db:
            p = service.authenticate(db, token)
        if p.kind == "agent":  # agent tokens are MCP-surface only — the live feed is a dashboard thing
            await ws.close(code=4401)
            return
        user_id, username = p.user.id, p.user.username
    except service.ServiceError:
        await ws.close(code=4401)
        return

    global _main_loop
    _main_loop = asyncio.get_running_loop()

    await ws.accept()
    wakeup = asyncio.Event()
    _clients[ws] = (user_id, wakeup)
    try:
        await ws.send_json({"type": "hello", "user": username})
        cursor = 0

        async def drain() -> int:
            """Send all new event rows; returns how many were sent."""
            nonlocal cursor
            with SessionLocal() as db:
                rows = db.execute(
                    select(m.Event, m.Job)
                    .join(m.Job, m.Job.id == m.Event.job_id)
                    .where(m.Job.user_id == user_id, m.Event.id > cursor)
                    .order_by(m.Event.id)
                    .limit(500)
                ).all()
            n = 0
            for event, job in rows:
                cursor = max(cursor, event.id)
                await ws.send_json(
                    {
                        "type": "event",
                        "job_id": job.id,
                        "event": {"seq": event.seq, "type": event.type, "text": event.text, "data": event.data, "at": event.created_at.isoformat() if event.created_at else None},
                    }
                )
                n += 1
            return n

        while True:
            # drop stale state from previous iterations before draining — a wakeup that
            # arrives during the drain is re-checked by the wait below (and any events it
            # signals are picked up in the post-wake drain).
            wakeup.clear()
            await drain()
            # wait for the next wakeup or safety-net timeout (~5 s) — catches cross-process events
            woken = False
            try:
                await asyncio.wait_for(wakeup.wait(), timeout=5.0)
                woken = True
            except asyncio.TimeoutError:
                pass
            if woken:
                # A write committed (deps._with_session wakes after commit). Re-drain so
                # any events it appended are delivered; if it appended NONE (metadata —
                # e.g. a job move: core/mcp_sessions.move_job "sorting the board is
                # metadata, not work"), send a tick. Clients refresh on ANY message;
                # without this the change is invisible to every other tab.
                if await drain() == 0:
                    await ws.send_json({"type": "tick"})
    except Exception:
        # client disconnect or server shutdown — exit quietly
        pass
    finally:
        _clients.pop(ws, None)
