"""In-house code review routes — propose / status / review a change on a job."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from core import schemas as s
from core import service
from core.db import SessionLocal
from server.deps import AuthUser, user_dep, _with_session

router = APIRouter()


class CodeBody(s.CodePropose):
    """Body model: canonical s.CodePropose caps minus job_id (path supplies it) —
    one source of truth for limits (docs/MCP_guardrails-plan.md Part 1.2)."""
    job_id: str = ""

@router.post("/api/v1/jobs/{job_id}/code", status_code=201)
def propose_code(job_id: str, payload: CodeBody, user: AuthUser = Depends(user_dep)) -> dict:
    def run(db):
        change = service.code_propose(db, user, s.CodePropose(job_id=job_id, title=payload.title, diff=payload.diff, base_sha=payload.base_sha, head_sha=payload.head_sha))
        return {"change_id": change.id, "version": change.version, "status": change.status}

    return _with_session(run, user=user)

@router.get("/api/v1/jobs/{job_id}/code")
def get_code(job_id: str, user: AuthUser = Depends(user_dep)) -> dict:
    with SessionLocal() as db:
        return service.code_status(db, user, job_id)

@router.patch("/api/v1/code/{change_id}")
def review_code(change_id: str, payload: s.CodeReview, user: AuthUser = Depends(user_dep)) -> dict:
    def run(db):
        change = service.code_review(db, user, change_id, payload)
        return {"status": change.status, "updated_at": change.updated_at}

    return _with_session(run, user=user)
