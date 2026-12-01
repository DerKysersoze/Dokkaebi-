"""Agent token minting — Marketo `client_credentials` (docs/MCP_guardrails-plan.md
Part 6.1). Contract:

    POST /api/v1/oauth/token            (JSON body — the secret NEVER in a URL)
    { "grant_type": "client_credentials",
      "client_id":  "<agent_id>",
      "client_secret": "<agent credential secret>" }

    200 { "access_token": "dkb_…", "token_type": "bearer",
          "expires_in": 3600, "scope": "<username>/<agent_name>" }
          # `expires_in` is always an int — env DOKKAEBI_TOKEN_TTL_SECONDS (default
          # 3600, core/credentials._ttl); agent tokens are the only TTL-bound rows
    400 { "error": "unsupported_grant_type" }
    401 { "error": "invalid_client" }     (unknown agent AND wrong secret — no enumeration)
    429 { "error": "too_many_requests" }  (brute-force throttle on failed mints)

The secret lives in the HOST's config (admin-managed); only the short-lived
token touches the wire, so a leak's blast radius ≤ its TTL (default 1 h).
"""

import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from core import service
from core.db import SessionLocal

router = APIRouter()

# Minimal brute-force guard (the only place a secret is tested): per client_id,
# 10 failed mints within 60 s → blocked for 60 s. In-memory — good enough for a
# single-node deployment; a multi-node one would move this to the store.
_WINDOW = 60.0
_MAX_FAILURES = 10
_failures: dict[str, list[float]] = {}
_blocked_until: dict[str, float] = {}


class TokenRequest(BaseModel):
    grant_type: str
    client_id: str
    client_secret: str


def _note_failure(client_id: str) -> None:
    now = time.monotonic()
    hits = [t for t in _failures.get(client_id, []) if now - t < _WINDOW]
    hits.append(now)
    _failures[client_id] = hits
    if len(hits) >= _MAX_FAILURES:
        _blocked_until[client_id] = now + _WINDOW


@router.post("/api/v1/oauth/token")
def issue_agent_token(req: TokenRequest) -> JSONResponse:
    if req.grant_type != "client_credentials":
        return JSONResponse(status_code=400, content={"error": "unsupported_grant_type"})
    if time.monotonic() < _blocked_until.get(req.client_id, 0):
        return JSONResponse(status_code=429, content={"error": "too_many_requests"})
    with SessionLocal() as db:
        try:
            result = service.mint_agent_token(db, req.client_id, req.client_secret)
            db.commit()
        except service.ServiceError as e:
            if e.status == 401:
                _note_failure(req.client_id)
            return JSONResponse(status_code=e.status, content={"error": "invalid_client" if e.status == 401 else e.message})
    _failures.pop(req.client_id, None)  # success clears the strike history
    return JSONResponse(
        status_code=200,
        content={
            "access_token": result["token"],
            "token_type": "bearer",
            "expires_in": result["expires_in"],
            "scope": result["scope"],
        },
    )
