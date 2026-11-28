"""Two-tier settings store (docs/mockups/admin-area/README.md).

One `settings` table serves both tiers:
  user_id IS NULL → deployment-level (admin-managed; affects every workspace)
  user_id set     → that workspace's user-level preference.

Every key has a validator and an environment fallback in core/config.py —
saved overrides win for new work, ops stays 12-factor (env is still the
source of defaults), and the worker / MCP server re-read at decision time,
so a saved change applies without a restart.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import llm
from . import models as m
from .common import ServiceError
from .config import settings


class _Missing:
    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<missing>"


MISSING = _Missing()

# ---------------------------------------------------------------- validators

def _bool(v: Any) -> bool:
    if not isinstance(v, bool):
        raise ServiceError(400, "expected a boolean (true/false)")
    return v


def _int(lo: int, hi: int):
    def check(v: Any) -> int:
        if isinstance(v, bool) or not isinstance(v, int):
            raise ServiceError(400, f"expected an integer between {lo} and {hi}")
        if not lo <= v <= hi:
            raise ServiceError(400, f"must be between {lo} and {hi}")
        return v

    return check


def _float(lo: float, hi: float):
    def check(v: Any) -> float:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ServiceError(400, f"expected a number between {lo} and {hi}")
        v = float(v)
        if not lo <= v <= hi:
            raise ServiceError(400, f"must be between {lo} and {hi}")
        return v

    return check


_BOARD_FILTERS = ("", "all", "active", "handoff", "completed", "failed")


def _board_filter(v: Any) -> str:
    v = (v or "").strip().lower() if isinstance(v, str) else ""
    if v not in _BOARD_FILTERS:
        raise ServiceError(400, f"expected one of {', '.join(filter(None, _BOARD_FILTERS))} (or empty)")
    return v


def _digest_pref(v: Any) -> str:
    """User's preferred first hop — a single 'provider:model' entry."""
    if not isinstance(v, str):
        raise ServiceError(400, "expected a string like 'openai:gpt-4o-mini' (or empty)")
    v = v.strip()
    if not v:
        return ""
    entries = llm.parse_chain(v)
    if len(entries) != 1:
        raise ServiceError(400, "expected exactly one provider:model entry")
    provider = entries[0][0]
    if provider not in ("openai", "anthropic", "ollama"):
        raise ServiceError(400, f"unknown provider '{provider}' (deployment must provision it)")
    return v


def _chain(v: Any) -> str:
    """Deployment digest fallback chain — 'provider:model,provider:model,…'."""
    if not isinstance(v, str):
        raise ServiceError(400, "expected a comma-separated provider:model list")
    entries = llm.parse_chain(v.strip())
    for provider, model in entries:
        if provider not in ("openai", "anthropic", "ollama"):
            raise ServiceError(400, f"unknown provider '{provider}'")
        if not model:
            raise ServiceError(400, f"'{provider}' needs a model name (provider:model)")
    return v.strip()


# ---------------------------------------------------------------- registries
# Ordered (key → validator → env-default) tuples — order drives the console UI.

USER_KEYS: list[tuple[str, Any, Any]] = [
    ("board_default_filter", _board_filter, ""),
    ("board_group_by_workflow", _bool, False),
    ("sessions_strip_visible", _bool, True),
    ("sessions_strip_limit", _int(1, 20), 4),
    ("digest_pref", _digest_pref, ""),
]

ADMIN_KEYS: list[tuple[str, Any, Any]] = [
    ("allow_open_signup", _bool, settings.allow_open_signup),
    ("digest_chain", _chain, settings.digest_chain),
    ("llm_timeout_seconds", _float(1.0, 300.0), float(settings.llm_timeout_seconds)),
    ("embed_timeout_seconds", _float(0.5, 60.0), float(settings.embed_timeout_seconds)),
    ("session_split_gap_seconds", _int(5, 7 * 86_400), settings.session_split_gap_seconds),
    ("reaper_idle_seconds", _int(30, 7 * 86_400), settings.reaper_idle_seconds),
    ("diff_inline_max", _int(1024, 100_000_000), settings.diff_inline_max),
    ("token_ttl_seconds", _int(60, 30 * 86_400), settings.token_ttl_seconds),
    ("tokens_never_expire", _bool, False),
]

_USER_BY_KEY = {k: (validate, default) for k, validate, default in USER_KEYS}
_ADMIN_BY_KEY = {k: (validate, default) for k, validate, default in ADMIN_KEYS}


def _row(db: Session, key: str, user_id: str | None) -> m.Setting | None:
    if user_id is None:
        return db.scalar(select(m.Setting).where(m.Setting.key == key, m.Setting.user_id.is_(None)))
    return db.scalar(select(m.Setting).where(m.Setting.key == key, m.Setting.user_id == user_id))


def _get(db: Session, registry: dict[str, tuple[Any, Any]], key: str, user_id: str | None) -> tuple[Any, str]:
    """(value, source) — 'saved' when a row exists, else the env default."""
    if key not in registry:
        raise ServiceError(400, f"unknown setting '{key}'")
    validate, default = registry[key]
    row = _row(db, key, user_id)
    if row is None:
        return default, "env"
    value = validate(row["value"] if isinstance(row.value, dict) else row.value)  # JSON round-trip guard
    return value, "saved"


# ---------------------------------------------------------------- views

def _view(db: Session, registry_list: list[tuple[str, Any, Any]], user_id: str | None) -> list[dict]:
    out = []
    for key, validate, default in registry_list:
        value, source = _get(db, dict((k, (v, d)) for k, v, d in registry_list), key, user_id)
        out.append({"key": key, "value": value, "source": source, "default": default})
    return out


def user_settings_view(db: Session, user: m.User) -> list[dict]:
    """This workspace's user-level settings (effective values + provenance)."""
    return _view(db, USER_KEYS, user.id)


def admin_settings_view(db: Session) -> list[dict]:
    """Deployment-level settings — readable by every signed-in workspace."""
    return _view(db, ADMIN_KEYS, None)


# ---------------------------------------------------------------- writes

def _apply(db: Session, registry: dict[str, tuple[Any, Any]], user_id: str | None, actor: m.User, payload: dict) -> list[dict]:
    """Write a {key: value} batch. `null` resets that key to the env default
    (the row is deleted — resolution falls back to core/config.py)."""
    if not isinstance(payload, dict):
        raise ServiceError(400, "expected a {key: value} object")
    for key, raw in payload.items():
        if key not in registry:
            raise ServiceError(400, f"unknown setting '{key}'")
        row = _row(db, key, user_id)
        if raw is None:  # reset-to-env — the UI's per-row action
            if row is not None:
                db.delete(row)
            continue
        validate = registry[key][0]
        try:
            value = validate(raw)
        except ServiceError as e:
            raise ServiceError(400, f"{key}: {e.message}") from None
        if row is None:
            row = m.Setting(key=key, user_id=user_id, updated_by=actor.id)
            db.add(row)
        row.value = value  # type: ignore[assignment]  (JSON column stores scalars fine)
        row.updated_by = actor.id
    db.flush()
    registry_list = USER_KEYS if user_id is not None else ADMIN_KEYS
    return _view(db, registry_list, user_id)


def set_user_settings(db: Session, user: m.User, payload: dict) -> list[dict]:
    """Write this workspace's user-level preferences (own rows only)."""
    return _apply(db, _USER_BY_KEY, user.id, user, payload)


def set_admin_settings(db: Session, actor: m.User, payload: dict) -> list[dict]:
    """Write deployment-level settings. Caller enforces the admin role."""
    return _apply(db, _ADMIN_BY_KEY, None, actor, payload)


# ---------------------------------------------------------------- live resolution
# Called by the worker and the MCP server AT DECISION TIME — a saved change
# applies to new work immediately, no restart (single-row reads, cheap).

def user_value(db: Session, key: str, user_id: str | None):
    validate, default = _USER_BY_KEY[key]
    row = _row(db, key, user_id) if user_id is not None else None
    return validate(row.value) if row is not None else default


def admin_value(db: Session, key: str):
    """Deployment-level effective value (saved override → env default)."""
    validate, default = _ADMIN_BY_KEY[key]
    row = _row(db, key, None)
    return validate(row.value) if row is not None else default


def split_gap_seconds(db: Session) -> int:
    """Long-lived-connection split gap (the LM Studio knob)."""
    try:
        return int(admin_value(db, "session_split_gap_seconds"))
    except Exception:
        return int(settings.session_split_gap_seconds)  # observation must never break a call


def reaper_idle_seconds(db: Session) -> int:
    """Stale-session reaper idle threshold (was hardcoded to 900 in the worker)."""
    try:
        return int(admin_value(db, "reaper_idle_seconds"))
    except Exception:
        return int(settings.reaper_idle_seconds)


def token_ttl_seconds(db: Session) -> int:
    """Lifetime (s) for newly issued tokens — user tokens and agent tokens alike.
    Resolved at MINT TIME (auth and the reaper enforce the stored `expires_at`,
    so a saved change never invalidates already-issued tokens)."""
    try:
        return int(admin_value(db, "token_ttl_seconds"))
    except Exception:
        return int(settings.token_ttl_seconds)


def token_ttl(db: Session) -> int | None:
    """TTL (s) for newly issued tokens — user and agent alike. None when the
    `tokens_never_expire` admin setting is on: tokens are then minted with
    `expires_at NULL` (immortal until rotated/revoked). Resolved at MINT TIME —
    a saved change never invalidates already-issued tokens."""
    try:
        if bool(admin_value(db, "tokens_never_expire")):
            return None
    except Exception:
        pass
    return token_ttl_seconds(db)


def digest_chain_entries(db: Session | None, user_id: str | None = None) -> list[tuple[str, str]]:
    """Ordered provider:model chain for a job's digests.

    The workspace's `digest_pref` (if set and provisioned) becomes the FIRST
    hop; then the deployment chain fills in as fallbacks — duplicates dropped,
    order preserved. Works offline: an empty result still yields the template
    digest downstream."""
    base = settings.digest_chain
    if db is not None:
        try:
            row = _row(db, "digest_chain", None)
            if row is not None:
                base = str(row.value or "")
        except Exception:
            pass  # DB hiccup → env chain; digests must keep working
    entries = llm.parse_chain(base)
    pref = ""
    if db is not None and user_id is not None:
        try:
            row = _row(db, "digest_pref", user_id)
            if row is not None:
                pref = str(row.value or "").strip()
        except Exception:
            pass
    if pref:
        head = llm.parse_chain(pref)[0]
        entries = [e for e in entries if e != head]
        entries.insert(0, head)
    return entries
