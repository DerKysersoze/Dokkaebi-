"""In-house code review tools — propose/status."""

from ..instance import mcp
from ..runtime import _run

from core import schemas as s
from core import service
from core.tools import TOOLS

@mcp.tool(name="code_propose", description=TOOLS["code_propose"])
def code_propose(job_id: str, title: str, diff: str, base_sha: str = "", head_sha: str = "") -> dict:
    def fn(db, user):
        change = service.code_propose(db, user, s.CodePropose(job_id=job_id, title=title, diff=diff, base_sha=base_sha, head_sha=head_sha))
        return {"change_id": change.id, "status": change.status}

    return _run(fn)

@mcp.tool(name="code_status", description=TOOLS["code_status"])
def code_status(job_id: str) -> dict:
    def fn(db, user):
        return service.code_status(db, user, job_id)

    return _run(fn)
