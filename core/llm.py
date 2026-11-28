"""Provider-routable LLM calls with a fallback chain.

Order comes from DOKKAEBI_DIGEST_CHAIN (default: openai → anthropic → ollama).
Entries without credentials are skipped. If every provider fails (or none is
configured), callers fall back to the deterministic template digest — the
system always works, including fully offline.
"""

import json
import os
import re
from typing import Optional

import httpx

from . import workflows as wf
from .config import settings

SYSTEM_PROMPT = (
    "You are Dokkaebi's digest engine. Summarize an AI agent's work from its event log. "
    'Return ONLY JSON: {"headline": string(<=140 chars, one sentence: what happened and the current state), '
    '"work_type": one of code|debug|research|writing|data|ops|review|support|planning|custom (which kind of work this job is), '
    '"facts": object of at most 6 {snake_case key: one-line value} — the concrete facts that matter for that kind of work '
    "(e.g. root_cause/smoke_call for debug, sources/findings for research, draft/words for writing, runs_ok/runs_failed for ops), "
    '"outcome": string(<=120 chars, the result stated in that work type\'s own terms, e.g. "Root cause: X — fix verified" or "7 sources · 3 findings"), '
    '"done": string[], "in_progress": string[], "next": string[], "risks": string[], "open_questions": string[]}. '
    "Be concrete and use the events' own words where possible."
)


def parse_chain(cfg: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for part in (cfg or "").split(","):
        part = part.strip()
        if not part:
            continue
        provider, _, model = part.partition(":")
        out.append((provider.strip(), model.strip()))
    return out


def _credentials_ok(provider: str) -> bool:
    if provider == "anthropic":
        return bool(os.environ.get("ANTHROPIC_API_KEY"))
    if provider == "openai":
        return bool(os.environ.get("OPENAI_API_KEY"))
    if provider == "ollama":
        return True  # local; the call itself may fail and be skipped
    return False


def _call(provider: str, model: str, user_prompt: str, system: str = SYSTEM_PROMPT, max_tokens: int = 700) -> str:
    timeout = settings.llm_timeout_seconds
    if provider == "anthropic":
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": os.environ["ANTHROPIC_API_KEY"],
                "anthropic-version": "2023-06-01",
            },
            json={
                "model": model,
                "max_tokens": max_tokens,
                "system": system,
                "messages": [{"role": "user", "content": user_prompt}],
            },
            timeout=timeout,
        )
        r.raise_for_status()
        return r.json()["content"][0]["text"]

    if provider == "openai":
        r = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
            json={
                "model": model,
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=timeout,
        )
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]

    if provider == "ollama":
        base = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        r = httpx.post(
            f"{base}/api/chat",
            json={
                "model": model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_prompt},
                ],
            },
            timeout=timeout,
        )
        r.raise_for_status()
        return r.json()["message"]["content"]

    raise ValueError(f"unknown provider: {provider}")


def _parse_json(raw: str) -> Optional[dict]:
    raw = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", raw, re.DOTALL)
    if fence:
        raw = fence.group(1).strip()
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def generate_digest(user_prompt: str, chain: Optional[list[tuple[str, str]]] = None) -> tuple[Optional[dict], str]:
    """Walk the fallback chain. Returns (parsed_digest, model_used) or (None, 'template').
    `chain` may be pre-resolved per workspace (user digest pref → deployment
    chain — core/settings.digest_chain_entries); default is the env chain."""
    entries = chain if chain is not None else parse_chain(settings.digest_chain)
    for provider, model in entries:
        if not _credentials_ok(provider):
            continue
        try:
            raw = _call(provider, model, user_prompt)
            digest = _parse_json(raw)
            if digest and str(digest.get("headline", "")).strip():
                for key in ("done", "in_progress", "next", "risks", "open_questions"):
                    if not isinstance(digest.get(key), list):
                        digest[key] = []
                # workflow-aware fields: keep only what is well-formed (the card
                # falls back to deterministic derivation when these are absent)
                if not (isinstance(digest.get("work_type"), str) and digest["work_type"] in wf.WORKFLOWS):
                    digest.pop("work_type", None)
                if isinstance(digest.get("facts"), dict):
                    digest["facts"] = {str(k): str(v)[:120] for k, v in list(digest["facts"].items())[:8]}
                else:
                    digest.pop("facts", None)
                if not (isinstance(digest.get("outcome"), str) and digest["outcome"].strip()):
                    digest.pop("outcome", None)
                return digest, f"{provider}:{model}"
        except Exception:
            continue  # try the next provider in the chain
    return None, "template"


def build_digest_prompt(job, events) -> str:
    lines = [f"TASK: {job.task}", f"STATUS: {job.status}", "EVENTS (oldest→newest):"]
    for e in events[-40:]:
        d = e.data
        ds = ""
        if d:
            try:
                ds = " data=" + json.dumps(d, default=str)[:300]
            except (TypeError, ValueError):
                ds = ""
        lines.append(f"[{e.type}] {e.text}{ds}")
    return "\n".join(lines)


ANSWER_SYSTEM = (
    "You are Dokkaebi's query assistant over an AI agent work log. "
    "Answer the user's question using ONLY the provided evidence. Be concise (<=120 words). "
    "Cite sources inline like (agent·seq). If the evidence is insufficient, say exactly what is missing."
)


def answer_question(user_prompt: str) -> tuple[Optional[str], str]:
    """Walk the same fallback chain; (None, 'template') when no model is reachable."""
    for provider, model in parse_chain(settings.digest_chain):
        if not _credentials_ok(provider):
            continue
        try:
            return _call(provider, model, user_prompt, system=ANSWER_SYSTEM), f"{provider}:{model}"
        except Exception:
            continue
    return None, "template"


def generate_text(user_prompt: str, system: str, max_tokens: int = 700) -> tuple[Optional[str], str]:
    """Custom system prompt + output budget over the same fallback chain
    (Project-Swarm reports — docs/project-swarm.md). (None, 'template') when no
    model is reachable; callers then fall back to a deterministic report."""
    for provider, model in parse_chain(settings.digest_chain):
        if not _credentials_ok(provider):
            continue
        try:
            return _call(provider, model, user_prompt, system=system, max_tokens=max_tokens), f"{provider}:{model}"
        except Exception:
            continue
    return None, "template"
