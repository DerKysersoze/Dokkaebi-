"""Work-log and transcript import routes (P3 MD work logs + P5 native transcripts)."""
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from core import schemas as s
from core import service
from server.deps import AuthUser, user_dep, _with_session

router = APIRouter()


@router.post("/api/v1/worklogs")
def import_worklog(payload: s.WorklogImport, user: AuthUser = Depends(user_dep)):
    """P3 MD work-log import (docs/session-capture.md, format in docs/md-worklog-format.md):
    the no-MCP path for clients that can write files but not call tools — Aider,
    plain Ollama harnesses, ChatGPT-style artifact environments. One file = one job;
    idempotent per entry (re-import of unchanged content is a no-op; new lines append
    exactly those events). 201 when the session's job was created, 200 on resume."""

    def run(db):
        return service.import_worklog(db, user, payload.content, source_file=payload.source_file)

    result = _with_session(run, user=user)
    return JSONResponse(status_code=201 if result.get("created_job") else 200, content=result)

@router.post("/api/v1/transcripts")
def import_transcript(payload: s.TranscriptImport, user: AuthUser = Depends(user_dep)):
    """P5 native transcript import (docs/session-capture.md; mapping in docs/
transcript-importers.md): Claude Code JSONL sessions land on the dashboard through
the SAME ingestion path as MD work logs — one file = one job flagged `source:
imported`, idempotent per entry. 201 when the session's job was created, 200 resumed."""

    def run(db):
        return service.import_transcript(
            db, user, payload.format, payload.content, source_file=payload.source_file
        )

    result = _with_session(run, user=user)
    return JSONResponse(status_code=201 if result.get("created_job") else 200, content=result)
