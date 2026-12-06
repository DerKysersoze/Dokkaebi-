"""Embeddings with the same always-works contract as digests:

openai → ollama → local hashing embedder (offline, deterministic, lexical-overlap
aware). Vectors are stored as JSON on the event row so the same code runs on
Postgres and SQLite; a pgvector + HNSW path can replace the in-process cosine
when the Postgres deployment grows.
"""

import hashlib
import math
import os
import re
import time

import httpx

from . import keys
from .config import settings

# Circuit breaker for unreachable providers. A provider that fails once is skipped
# entirely (no network call) until the cooldown expires — results are unchanged
# (the fallback chain below still runs and produces identical output), only the
# per-call timeout cost is avoided. Without this, every search and every event in a
# worker batch pays ~290–430ms against an unreachable host before falling back.
_unavailable_until: dict[str, float] = {}
COOLDOWN_SECONDS = 30.0


def _skip(provider: str) -> bool:
    until = _unavailable_until.get(provider)
    if until is None:
        return False
    if time.monotonic() < until:
        return True
    del _unavailable_until[provider]  # cooldown expired — try again
    return False


def _mark_failed(provider: str, seconds: float = COOLDOWN_SECONDS) -> None:
    _unavailable_until[provider] = time.monotonic() + seconds


def _clear(provider: str) -> None:
    _unavailable_until.pop(provider, None)


def _openai(text: str, model: str) -> list[float]:
    r = httpx.post(
        "https://api.openai.com/v1/embeddings",
        headers={"Authorization": f"Bearer {keys.get_key('openai')}"},
        json={"model": model, "input": text},
        timeout=settings.embed_timeout_seconds,
    )
    r.raise_for_status()
    return r.json()["data"][0]["embedding"]


def _ollama(text: str, model: str) -> list[float]:
    host = os.environ.get("OLLAMA_HOST") or os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
    base = (host if host.startswith("http") else "http://" + host).rstrip("/")
    r = httpx.post(
        f"{base}/api/embeddings",
        json={"model": model, "prompt": text},
        timeout=settings.embed_timeout_seconds,
    )
    r.raise_for_status()
    return r.json()["embedding"]


def _hash_embed(text: str, dim: int = 256) -> list[float]:
    """Deterministic feature-hashing embedder: token → signed bucket.
    Gives working similarity (shared-term overlap) with zero external deps."""
    vec = [0.0] * dim
    for tok in re.split(r"[^a-z0-9]+", text.lower()):
        if not tok:
            continue
        h = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16)
        sign = 1.0 if (h >> 8) % 2 == 0 else -1.0
        vec[h % dim] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def embed(text: str) -> tuple[list[float], str]:
    text = text[:2000]
    if keys.has_key("openai") and not _skip("openai"):  # saved (admin-console) key wins over env — docs/models-keys-plan.md
        try:
            vec = _openai(text, os.environ.get("DOKKAEBI_EMBED_MODEL", "text-embedding-3-small"))
            _clear("openai")
            return vec, "openai"
        except Exception:
            _mark_failed("openai")
    if not _skip("ollama"):
        try:
            vec = _ollama(text, os.environ.get("DOKKAEBI_OLLAMA_EMBED_MODEL", "nomic-embed-text"))
            _clear("ollama")
            return vec, "ollama"
        except Exception:
            _mark_failed("ollama")
    return _hash_embed(text), "local-hash"


def cosine(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b:
        return 0.0
    n = min(len(a), len(b))
    return sum(x * y for x, y in zip(a[:n], b[:n]))  # vectors are L2-normalized
