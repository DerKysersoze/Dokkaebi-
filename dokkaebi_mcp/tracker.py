"""Server-side automatic session logging — works for ANY client, needs zero
cooperation from the agent. See docs/session-capture.md."""

import atexit
import contextvars
import json
import os
import time
from typing import Optional

from .auth import _per_request_token

from core import models as m
from core import service
from core.config import settings
from core.db import SessionLocal

current_session_key: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar(
    "dokkaebi_session_key", default=None
)

# P1 call log: how much of {method, params} to keep per observed message.
# Bounded on purpose — this is an audit digest, not a payload store. Secrets may
# appear here; the read-path redaction design (docs/session-capture.md) covers it.
ARGS_DIGEST_LIMIT = 2048

class SessionTracker:
    """Server-side automatic session logging — works for ANY client, needs zero
    cooperation from the agent.

    Records the MCP connection handshake (client name/version/protocol), every
    tool call (success or error), and the session close. Sessions are keyed by
    the connection-scoped ServerSession, so a long-lived HTTP server can hold
    several at once; stdio servers close theirs at process exit (atexit).
    Observation never breaks the connection — every hook swallows its own errors.
    """

    def __init__(self, transport: str = "stdio", split_gap_seconds: int | None = None):
        self.transport = transport
        # Idle gap after which the NEXT request on a connection starts a fresh
        # session row. Hosts like LM Studio reuse ONE stdio pipe for every chat,
        # so without splitting each app lifetime would log exactly one session.
        # Resolved LIVE at decision time (admin setting `session_split_gap_seconds`
        # → env default) so an admin-console change applies without a restart;
        # pass split_gap_seconds=-1 to force a split before every request — tests.
        self._split_gap_override = int(split_gap_seconds) if split_gap_seconds is not None else None
        self._sessions: dict[int, str] = {}        # key -> mcp_sessions.id
        self._user_by_key: dict[int, str] = {}
        self._clientinfo_by_key: dict[int, tuple[str, str, str]] = {}  # for gap re-opens
        self._last_request_at: dict[int, float] = {}                   # monotonic clock
        self._keyrefs: dict[int, object] = {}      # keep key objects alive so id() stays stable
        self._fallback_key = object()              # used when ctx.session is absent

    # -- internals -------------------------------------------------------------
    def _key(self, ctx) -> int:
        # Key by the CONNECTION, not the request: the SDK builds a fresh
        # ServerSession per inbound message, so only its _connection object
        # (one per client connection) is stable across the handshake, the
        # tool calls, and the close.
        session = getattr(ctx, "session", None)
        obj = getattr(session, "_connection", None) or session or self._fallback_key
        self._keyrefs[id(obj)] = obj
        return id(obj)

    def _resolve_user_id(self) -> str | None:
        """Best-effort user for a session row: per-request bearer first — HTTP
        transports authenticate every request, so the row is attributed at
        `initialize` (no backfill); then the stdio identity (agent credential
        → its owning user, or the legacy DOKKAEBI_TOKEN)."""
        try:
            tok = _per_request_token()
            if tok:
                with SessionLocal() as db:
                    return service.authenticate(db, tok).user.id  # agent tokens attribute to the agent's user
            from .runtime import _token  # stdio: credential (Option B) or DOKKAEBI_TOKEN
            with SessionLocal() as db:
                return service.authenticate(db, _token()).user.id
        except Exception:
            return None

    @staticmethod
    def _client_info(params: dict | None) -> tuple[str, str, str]:
        client = (params or {}).get("clientInfo") or {}
        return (
            str(client.get("name") or ""),
            str(client.get("version") or ""),
            str((params or {}).get("protocolVersion") or ""),
        )

    def _open(self, key: int, name: str = "", version: str = "", protocol_version: str = "") -> None:
        user_id = self._resolve_user_id()
        with SessionLocal() as db:
            s = service.open_mcp_session(
                db,
                user_id,
                client_name=name,
                client_version=version,
                protocol_version=protocol_version,
                transport=self.transport,
            )
            db.commit()  # sessions do NOT auto-commit on context exit
        self._sessions[key] = s.id
        if user_id:
            self._user_by_key[key] = user_id

    def _close(self, key: int) -> None:
        sid = self._sessions.get(key)
        if sid is None:
            return
        try:
            with SessionLocal() as db:
                service.close_mcp_session(db, sid)
                db.commit()
        except Exception:
            pass  # observation never breaks the connection

    def _row_alive(self, key: int) -> bool:
        """Does the mcp_sessions row we last opened still exist? A connection
        outlives its rows: an admin wipe, DB reset, or manual cleanup can delete
        them while this process keeps holding the id in memory — and SQLite does
        not enforce the events FK, so every write would silently orphan. A DB
        hiccup reads as 'alive' (no re-open storm); the next request retries."""
        sid = self._sessions.get(key)
        if sid is None:
            return False
        try:
            with SessionLocal() as db:
                return db.get(m.MCPSession, sid) is not None
        except Exception:
            return True

    def _gap_seconds(self) -> int:
        """Effective long-lived-connection split gap, resolved at decision time.
        Observation never breaks the connection — DB hiccups fall back to env."""
        if self._split_gap_override is not None:
            return self._split_gap_override
        try:
            from core import settings as st
            with SessionLocal() as db:
                return st.split_gap_seconds(db)
        except Exception:
            return int(settings.session_split_gap_seconds)

    def _maybe_split(self, key: int, params: dict | None, method: str) -> None:
        """The connection went idle beyond the split gap (admin setting → env
        default, resolved per request) → this request starts a NEW logical session:
        close the row it was logging into and open a fresh one (same client identity).
        A re-handshake after the gap uses the fresh initialize's client info;
        anything else reuses what we recorded."""
        last = self._last_request_at.get(key)
        if last is None or key not in self._sessions:
            return
        if time.monotonic() - last <= self._gap_seconds():
            return
        info = self._client_info(params) if method == "initialize" else self._clientinfo_by_key.get(key, ("", "", ""))
        self._close(key)
        try:
            self._open(key, *info)
            self._clientinfo_by_key[key] = info
        except Exception:
            pass  # if the open fails, note_mcp_activity re-opens the row on the next call

    def _note(self, key: int, error: bool) -> None:
        sid = self._sessions.get(key)
        if not sid:
            return
        with SessionLocal() as db:
            service.note_mcp_activity(db, sid, user_id=self._user_by_key.get(key), error=error)
            db.commit()

    def session_id_for(self, key: int) -> str | None:
        """The mcp_sessions row for this connection (if any). Tool handlers
        must link jobs on THEIR OWN open transaction — never open a nested
        session while the outer write transaction holds the SQLite lock."""
        return self._sessions.get(key)

    def close_all(self) -> None:
        for sid in set(self._sessions.values()):
            try:
                with SessionLocal() as db:
                    service.close_mcp_session(db, sid)
                    db.commit()
            except Exception:
                pass

    def _safe_note(self, key: int, error: bool) -> None:
        try:
            self._note(key, error)
        except Exception:
            pass

    # -- P1 call log (every observed message, no agent cooperation) --------------
    def _record(self, key: int, method: str, params: dict | None, error: bool, t0: float) -> None:
        """Append one observed MCP message to the session's call log."""
        if method == "ping":  # keep protocol noise out of the log
            return
        sid = self._sessions.get(key)
        if not sid:
            return
        tool_name: str | None = None
        p = params or {}
        name = p.get("name")
        if isinstance(name, str) and name:
            tool_name = name[:128]
        args_digest: str | None = None
        try:
            raw = json.dumps({"method": method, "params": p}, default=str)
        except Exception:
            raw = None
        if raw is not None:
            args_digest = raw[:ARGS_DIGEST_LIMIT] + ("…" if len(raw) > ARGS_DIGEST_LIMIT else "")
        with SessionLocal() as db:
            service.record_mcp_session_event(
                db,
                sid,
                method=method,
                tool_name=tool_name,
                args_digest=args_digest,
                is_error=bool(error),
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )
            db.commit()

    def _safe_record(self, key: int, method: str, params: dict | None, error: bool, t0: float) -> None:
        try:
            self._record(key, method, params, error, t0)
        except Exception:
            pass  # observation never breaks the connection

    # -- middleware entry point -------------------------------------------------
    async def __call__(self, ctx, call_next):
        method = getattr(ctx, "method", "") or ""
        key = self._key(ctx)
        params = dict(getattr(ctx, "params", None) or {})

        if key not in self._sessions:
            if method == "initialize":
                try:
                    info = self._client_info(params)
                    self._open(key, *info)
                    self._clientinfo_by_key[key] = info
                except Exception:
                    pass
        elif not self._row_alive(key):
            # Our row disappeared from under the live connection (wipe/reset).
            # Re-open a fresh session for THIS request instead of orphaning it —
            # observation must keep landing in a visible row.
            try:
                if method == "initialize":
                    info = self._client_info(params)  # re-handshake carries fresh identity
                else:
                    info = self._clientinfo_by_key.get(key, ("", "", ""))
                self._open(key, *info)
                self._clientinfo_by_key[key] = info
            except Exception:
                pass  # if the open fails, the next request retries the re-open
        else:
            self._maybe_split(key, params, method)

        self._last_request_at[key] = time.monotonic()
        token = current_session_key.set(key)
        error = False
        t0 = time.perf_counter()
        try:
            try:
                result = await call_next(ctx)
                if isinstance(result, dict) and result.get("isError"):
                    error = True
            finally:
                current_session_key.reset(token)
        except Exception:
            self._safe_record(key, method, params, True, t0)
            if method == "tools/call":
                self._safe_note(key, True)
            raise
        self._safe_record(key, method, params, error, t0)
        if method == "tools/call":
            self._safe_note(key, error)
        return result

tracker = SessionTracker(transport="stdio")  # __main__ sets the real transport
atexit.register(tracker.close_all)
