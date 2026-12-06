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

import re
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


# ---------------------------------------------------------------- password policy
# Admin-settable (2026-11-29, docs/auth-redesign-plan.md §5.4). Default
# (Q2 confirmed): min length 8, NO character-class requirements.

DEFAULT_PASSWORD_POLICY: dict = {
    "min_length": 8,
    "require_upper": False,
    "require_digit": False,
    "require_symbol": False,
}


def _password_policy(v: Any) -> dict:
    """Validator for the `password_policy` admin setting. Partial objects are
    accepted — omitted keys fall back to the defaults. Enforced at password
    SET time (core/invites.check_password_policy), never retroactively."""
    if not isinstance(v, dict):
        raise ServiceError(400, "expected an object {min_length, require_upper, require_digit, require_symbol}")
    out = dict(DEFAULT_PASSWORD_POLICY)
    if "min_length" in v:
        out["min_length"] = _int(8, 64)(v["min_length"])
    for key in ("require_upper", "require_digit", "require_symbol"):
        if key in v:
            out[key] = _bool(v[key])
    return out


# ---------------------------------------------------------------- app theme
# Per-user UI theme (nav-unification DEPLOY_PLAN phase 0, decisions locked
# 2026-12-03: D2 = per-server). "dark" = the existing neutral zinc look
# (default); "slate" = cool blue-gray (mockup option C). "ember" (option B)
# stays a dev-only experiment — intentionally NOT offered here.
THEMES: tuple[str, ...] = ("dark", "slate")


def _theme(v: Any) -> str:
    if not isinstance(v, str) or v not in THEMES:
        raise ServiceError(400, f"expected one of: {', '.join(THEMES)}")
    return v


# ---------------------------------------------------------------- digest chain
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


# ---------------------------------------------------------------- harness models
# AI harness (docs/ai-harness-plan.md §5 Phase 1) — the per-chat model registry.
# `chat_models` (admin) provisions the picker's options; `chat_pref` (user) picks
# one (empty = the auto fallback chain). No secrets live here — keys are env-only
# (an entry's `key_env` NAMES the var), so the whole value is browser-safe.

def _chat_models(v: Any) -> dict:
    """Admin-provisioned harness model entries. Shape:
    {entry_id: {label, provider, model, base_url?, key_env?, local?}} where
    provider is openai|anthropic|openai-compatible."""
    if not isinstance(v, dict) or not v:
        raise ServiceError(400, "expected a non-empty object {entry_id: {label, provider, model, ...}}")
    out: dict = {}
    for k, e in list(v.items())[:16]:
        k = str(k).strip()
        if not re.fullmatch(r"[a-z0-9_-]{1,32}", k):
            raise ServiceError(400, f"entry id '{k}' must be [a-z0-9_-] (max 32)")
        if not isinstance(e, dict):
            raise ServiceError(400, f"entry '{k}': expected an object")
        provider = str(e.get("provider") or "").strip()
        if provider not in ("openai", "anthropic", "openai-compatible"):
            raise ServiceError(400, f"entry '{k}': provider must be openai|anthropic|openai-compatible")
        model = str(e.get("model") or "").strip()
        if not model:
            raise ServiceError(400, f"entry '{k}': model name required")
        base = str(e.get("base_url") or "").strip().rstrip("/")
        if provider == "openai-compatible" and not base:
            raise ServiceError(400, f"entry '{k}': openai-compatible needs base_url (e.g. http://localhost:1234/v1)")
        key_env = str(e.get("key_env") or "").strip()
        if key_env and not re.fullmatch(r"[A-Z0-9_]{1,64}", key_env):
            raise ServiceError(400, f"entry '{k}': key_env must be an env var name (e.g. OPENAI_API_KEY)")
        out[k] = {
            "label": str(e.get("label") or k)[:64],
            "provider": provider,
            "model": model[:128],
            "base_url": base[:255],
            "key_env": key_env,
            "local": bool(e.get("local")),
        }
    return out


def _chat_pref(v: Any) -> str:
    """The user's preferred harness model entry id (empty = the auto chain)."""
    if not isinstance(v, str):
        raise ServiceError(400, "expected an entry id string like 'lmstudio' (or empty for auto)")
    v = v.strip()
    if v and not re.fullmatch(r"[a-z0-9_-]{1,32}", v):
        raise ServiceError(400, "expected an entry id like 'lmstudio' (or empty for auto)")
    return v


# ---------------------------------------------------------------- registries
# Ordered (key → validator → env-default) tuples — order drives the console UI.

USER_KEYS: list[tuple[str, Any, Any]] = [
    ("app_theme", _theme, "dark"),
    ("board_default_filter", _board_filter, ""),
    ("board_group_by_workflow", _bool, False),
    ("sessions_strip_visible", _bool, True),
    ("sessions_strip_limit", _int(1, 20), 4),
    ("digest_pref", _digest_pref, ""),
    ("chat_pref", _chat_pref, ""),
]

ADMIN_KEYS: list[tuple[str, Any, Any]] = [
    ("allow_open_signup", _bool, settings.allow_open_signup),
    ("digest_chain", _chain, settings.digest_chain),
    ("chat_models", _chat_models, llm.DEFAULT_CHAT_MODELS),
    ("llm_timeout_seconds", _float(1.0, 300.0), float(settings.llm_timeout_seconds)),
    ("embed_timeout_seconds", _float(0.5, 60.0), float(settings.embed_timeout_seconds)),
    ("session_split_gap_seconds", _int(5, 7 * 86_400), settings.session_split_gap_seconds),
    ("reaper_idle_seconds", _int(30, 7 * 86_400), settings.reaper_idle_seconds),
    ("diff_inline_max", _int(1024, 100_000_000), settings.diff_inline_max),
    # Password policy (2026-11-29, plan §5.4) — default min 8, no class
    # requirements (Q2). The old `token_ttl_seconds` + `tokens_never_expire`
    # rows were REMOVED with the rotation machinery (plan §5.6): session +
    # mcp tokens no longer expire. The env DOKKAEBI_TOKEN_TTL_SECONDS remains
    # solely as the Option B agent-token TTL default (core/config.py).
    ("password_policy", _password_policy, dict(DEFAULT_PASSWORD_POLICY)),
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
    # The `value` column is JSON (models.Setting): a dict for `password_policy`,
    # a scalar otherwise — the column deserializes both, so validate it directly
    # (no subscripting — `row["value"]` crashed the view on any dict row, 2026-11-29).
    value = validate(row.value)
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


def password_policy(db: Session) -> dict:
    """Effective deployment password policy (saved override → default).
    Read by core/invites.check_password_policy at decision time — a saved
    change applies to the next password set without a restart."""
    try:
        return admin_value(db, "password_policy")
    except Exception:
        return dict(DEFAULT_PASSWORD_POLICY)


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


def harness_models_view(db: Session, user) -> dict:
    """GET /api/v1/harness/models — the effective harness model registry.

    Browser-safe: each entry is label/model/provider (+ base_url, key flags) —
    NEVER credentials. Also carries the user's `chat_pref` (or null when it
    names an unprovisioned entry) and the `auto` chain order, so the picker and
    the 'LM Studio · up/down' pill have everything they need in one read."""
    raw = admin_value(db, "chat_models")
    models = llm.entries_from_dict(raw)
    chain_ids = llm.parse_chain_ids(settings.harness_chain)
    pref = ""
    try:
        pref = (user_value(db, "chat_pref", getattr(user, "id", None)) or "").strip()
    except Exception:
        pref = ""
    return {
        "models": [models[k].to_view() for k in models],  # registry order
        "chain": [i for i in chain_ids if i in models],
        "pref": pref,
        "pref_resolved": pref if pref in models else None,
    }
