"""Provider API-key store — docs/models-keys-plan.md (decisions locked 2026-12-04).

Deployment-level cloud credentials (openai, anthropic), managed from the admin
console's **Models & digests** section. Storage is ONE `settings` row
(key="provider_keys", user_id IS NULL) — deliberately kept OUT of the
ADMIN_KEYS registry in core/settings.py, because that registry's view is
readable by every signed-in workspace and credentials must never ride that path.

Encryption at rest (D2): Fernet. Master-key resolution order:
  1. env DOKKAEBI_SECRETS_MASTER_KEY (a raw Fernet key, or any passphrase →
     SHA-256-derived) — the ops/deployment path;
  2. a local key file next to the SQLite DB (`dokkaebi-secrets.key`),
     auto-generated on first need — the zero-config local path;
  3. neither → plaintext mode (status_view().encrypted=False; the UI warns).
Values that don't look like Fernet tokens (plaintext-mode leftovers, or a key
rotated out from under a saved row) are passed through as-is rather than
crashing — a bad credential must degrade to "hop skipped", never take the
digest path down.

Resolution order (D3): saved (decrypted) → environment → "". Read at decision
time (single-row read, no cache): rotating a key in the UI applies to the next
digest/harness/embedding call with NO restart — the same philosophy as the
two-tier settings store.

Token hygiene: key material is never logged, never echoed by any route (GET
returns status only), and never written into reports/diffs/context.md.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import pathlib
import threading
from typing import Optional

from sqlalchemy import select

from . import models as m
from .config import settings
from .db import SessionLocal

log = logging.getLogger("dokkaebi.keys")

PROVIDERS: tuple[str, ...] = ("openai", "anthropic")
ENV_FOR: dict[str, str] = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
ROW_KEY = "provider_keys"
MASTER_ENV = "DOKKAEBI_SECRETS_MASTER_KEY"
KEYFILE_NAME = "dokkaebi-secrets.key"

# A Fernet token is base64url of 0x80-prefixed bytes → always starts "gAAAAA".
_FERNET_PREFIX = "gAAAAA"

_lock = threading.Lock()
_fernet_cache = None  # Fernet | None
_resolved = False
_warned_plaintext = False


# ---------------------------------------------------------------- crypto

def keyfile_path() -> pathlib.Path:
    """The local secrets key file, next to the SQLite DB (cwd for non-sqlite)."""
    url = settings.database_url or ""
    if url.startswith("sqlite:///"):
        raw = url[len("sqlite:///"):]
        if raw and ":memory:" not in raw:
            try:
                return pathlib.Path(raw).parent / KEYFILE_NAME
            except OSError:
                pass
    return pathlib.Path(KEYFILE_NAME)


def _derive_fernet(secret: str):
    """Raw Fernet key → used directly; any passphrase → SHA-256-derived key."""
    from cryptography.fernet import Fernet

    raw = (secret or "").strip()
    if not raw:
        return None
    try:
        return Fernet(raw)  # valid urlsafe-b64 32-byte key — use as-is
    except Exception:
        digest = hashlib.sha256(raw.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))


def _generate_keyfile() -> Optional[str]:
    """Write a fresh Fernet key to the local key file; return the secret or None."""
    from cryptography.fernet import Fernet

    p = keyfile_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        secret = base64.urlsafe_b64encode(Fernet.generate_key()).decode("ascii")
        p.write_text(secret, encoding="ascii")
        try:
            p.chmod(0o600)  # no-op-ish on Windows; honored on POSIX
        except OSError:
            pass
        return secret
    except OSError as e:
        log.warning("secrets keyfile %s not writable (%s) — provider keys stored in PLAINTEXT", p, e)
        return None


def _resolve_fernet():
    """Fernet instance for at-rest encryption, or None (plaintext mode). Cached
    per process; env/keyfile changes need `_reset_cache()` (tests) or a restart."""
    global _fernet_cache, _resolved
    with _lock:
        if _resolved:
            return _fernet_cache
        _resolved = True
        try:
            import cryptography  # noqa: F401 — presence check, not a hard dep
        except ImportError:
            log.warning("cryptography not installed — provider keys stored in PLAINTEXT")
            return None
        master = (os.environ.get(MASTER_ENV) or settings.secrets_master_key or "").strip()
        if master:
            _fernet_cache = _derive_fernet(master)
            return _fernet_cache
        # No env master key → the local key file (auto-generated on first need).
        p = keyfile_path()
        try:
            if p.exists():
                secret = p.read_text(encoding="ascii").strip()
                if secret:
                    _fernet_cache = _derive_fernet(secret)
                    return _fernet_cache
            secret = _generate_keyfile()
            if secret:
                _fernet_cache = _derive_fernet(secret)
        except OSError:
            pass
        if _fernet_cache is None:
            global _warned_plaintext
            if not _warned_plaintext:
                _warned_plaintext = True
        return _fernet_cache


def _reset_cache() -> None:
    """Test hook — force crypto re-resolution (env/monkeypatch changes)."""
    global _fernet_cache, _resolved, _warned_plaintext
    with _lock:
        _fernet_cache = None
        _resolved = False
        _warned_plaintext = False


def _protect(value: str) -> str:
    f = _resolve_fernet()
    if f is None:
        return value
    return f.encrypt(value.encode("utf-8")).decode("ascii")


def _unprotect(value: str) -> str:
    """Decrypt a stored value; non-token (plaintext-mode) values pass through."""
    if not value:
        return ""
    if not value.startswith(_FERNET_PREFIX):
        return value
    f = _resolve_fernet()
    if f is None:
        return value
    from cryptography.fernet import InvalidToken

    try:
        return f.decrypt(value.encode("ascii")).decode("utf-8")
    except InvalidToken:
        # Key rotated out from under a saved row — treat as absent, never crash.
        log.warning("provider key row could not be decrypted (master key changed?) — treating as unset")
        return ""


# ---------------------------------------------------------------- storage

def _load_row(db) -> Optional[m.Setting]:
    return db.scalar(select(m.Setting).where(m.Setting.key == ROW_KEY, m.Setting.user_id.is_(None)))


def _saved_raw() -> dict[str, str]:
    """The stored (possibly encrypted) values, as they sit in the DB."""
    with SessionLocal() as db:
        row = _load_row(db)
        if row is None or not isinstance(row.value, dict):
            return {}
        return {str(k): str(v) for k, v in row.value.items() if str(v)}


def _saved_decrypted() -> dict[str, str]:
    raw = _saved_raw()
    return {k: _unprotect(v) for k, v in raw.items() if v}


def _upsert(values: dict, actor_id: Optional[str]) -> None:
    with SessionLocal() as db:
        row = _load_row(db)
        if not values:
            if row is not None:
                db.delete(row)
            db.commit()
            return
        if row is None:
            row = m.Setting(key=ROW_KEY, user_id=None, updated_by=actor_id)
            db.add(row)
        row.value = dict(values)
        row.updated_by = actor_id
        db.commit()


def _check_provider(provider: str) -> str:
    p = (provider or "").strip().lower()
    if p not in PROVIDERS:
        raise ValueError(f"unknown provider '{provider}' — expected one of: {', '.join(PROVIDERS)}")
    return p


def set_key(provider: str, value: str, actor_id: Optional[str] = None) -> None:
    """Store a provider key (encrypted at rest when crypto is available)."""
    p = _check_provider(provider)
    v = (value or "").strip()
    if not v:
        raise ValueError(f"{p}: key value is empty — use clear_key() to unset")
    values = _saved_raw()
    values[p] = _protect(v)
    _upsert(values, actor_id)


def clear_key(provider: str, actor_id: Optional[str] = None) -> None:
    """Remove the saved key — resolution falls back to the env var (D3)."""
    p = _check_provider(provider)
    values = _saved_raw()
    values.pop(p, None)
    _upsert(values, actor_id)


# ---------------------------------------------------------------- resolution

def get_key(provider: str, env_name: Optional[str] = None) -> str:
    """Effective key: saved (decrypted) → environment → "" (D3)."""
    p = (provider or "").strip().lower()
    saved = _saved_decrypted().get(p)
    if saved:
        return saved
    name = (env_name or ENV_FOR.get(p) or "").strip()
    return os.environ.get(name, "").strip() if name else ""


def has_key(provider: str) -> bool:
    return bool(get_key(provider))


# ---------------------------------------------------------------- views

def status_view() -> dict:
    """Browser-safe status — NEVER key material (decision D6: no fragments,
    not even last-4). GET on the route is admin-gated on top of this."""
    raw = _saved_raw()
    providers = {}
    for name in PROVIDERS:
        has_saved = bool(_unprotect(raw.get(name, "")))
        has_env = bool(os.environ.get(ENV_FOR[name], "").strip())
        source = "saved" if has_saved else ("env" if has_env else "none")
        providers[name] = {"set": has_saved or has_env, "saved": has_saved, "source": source}
    updated_at = None
    with SessionLocal() as db:
        row = _load_row(db)
        if row is not None and row.updated_at is not None:
            updated_at = row.updated_at.isoformat()
    return {"providers": providers, "encrypted": _resolve_fernet() is not None, "updated_at": updated_at}


def test_key(provider: str) -> tuple[bool, str]:
    """The UI's Test button (decision D5): the models-list ping PLUS a minimal
    chat-completion probe (max_tokens=1) that proves the EFFECTIVE key can
    actually run the harness chat — a key with no credits passes the free
    models-list but fails the probe with the provider's own words (e.g.
    "HTTP 429 — You have no credits remaining"), which is exactly what the
    admin needs to see. No network call when no key is configured."""
    import httpx

    try:
        p = _check_provider(provider)
    except ValueError as e:
        return False, str(e)
    k = get_key(p)
    if not k:
        return False, f"no {p} key configured — add one above (or set {ENV_FOR[p]} in the environment)"
    try:
        if p == "openai":
            r = httpx.get("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {k}"}, timeout=10.0)
            if r.status_code != 200:
                return False, f"provider responded {r.status_code}: {r.text[:180]}"
            model = (settings.openai_chat_model or "").strip() or "gpt-4o"
            c = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {k}"},
                json={"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "."}]},
                timeout=15.0,
            )
        else:
            r = httpx.get(
                "https://api.anthropic.com/v1/models",
                headers={"x-api-key": k, "anthropic-version": "2023-06-01"},
                timeout=10.0,
            )
            if r.status_code != 200:
                return False, f"provider responded {r.status_code}: {r.text[:180]}"
            model = (settings.anthropic_chat_model or "").strip() or "claude-sonnet-4-20250514"
            c = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": k, "anthropic-version": "2023-06-01"},
                json={"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "."}]},
                timeout=15.0,
            )
        if c.status_code >= 400:
            return False, f"key authenticates, but chat calls fail: HTTP {c.status_code}: {c.text[:180]}"
        return True, "key works — provider answered (models list + minimal chat probe)"
    except Exception as e:
        return False, f"call failed: {type(e).__name__}"