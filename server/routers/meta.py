"""Meta routes — health check and tool schemas (single source of truth = core/schemas.py)."""
from fastapi import APIRouter, Request

from core import schemas as s
from core.tools import TOOLS

router = APIRouter()


@router.get("/api/v1/healthz")
def healthz(request: Request) -> dict:
    return {"status": "ok", "version": request.app.version}

@router.get("/api/v1/tools")
def tools_list() -> list[dict]:
    """Tool schemas (single source of truth = core/schemas.py) so non-MCP
    clients (OpenAI function calling, etc.) can bind from the live server."""
    mapping = {
        "agent_register": s.AgentRegister,
        "job_create": s.JobCreate,
        "job_log": s.JobLog,
        "job_message": s.JobMessage,  # P2 conversation mirrors — bound by non-MCP clients too
        "job_status": s.JobStatusUpdate,
        "job_handoff": s.Handoff,
        "job_complete": s.JobClose,
        "job_fail": s.JobFail,
        "context_get": s.ContextGet,
        "context_search": s.SearchParams,
        "query_ask": s.AskParams,
        "code_propose": s.CodePropose,
    }
    return [
        {"name": name, "description": TOOLS[name], "parameters": model.model_json_schema()}
        for name, model in mapping.items()
    ]
