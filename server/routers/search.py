"""Search and ask routes — full-text + semantic search over the work log."""
from fastapi import APIRouter, Depends

from core import schemas as s
from core import service
from core.db import SessionLocal
from server.deps import AuthUser, user_dep

router = APIRouter()


@router.post("/api/v1/search")
def search(payload: s.SearchParams, user: AuthUser = Depends(user_dep)) -> dict:
    with SessionLocal() as db:
        return {"results": service.search(db, user, payload)}

@router.post("/api/v1/query")
def ask(payload: s.AskParams, user: AuthUser = Depends(user_dep)) -> dict:
    """Natural-language question over the work log (model-synthesized when a
    provider is reachable; ranked evidence + citations offline)."""
    with SessionLocal() as db:
        return service.ask(db, user, payload.question)
