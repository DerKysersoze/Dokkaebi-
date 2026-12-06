"""Shared primitives: errors, time helper, hashing, folder resolution and constants."""

import hashlib
import re
from datetime import datetime, timezone

EVENT_TYPES = ("system", "progress", "decision", "tool_call", "artifact", "error", "handoff", "note", "message")

# The six PUBLIC work kinds an agent may write (the MCP Literal enum). `system`,
# `handoff`, `message` are server/conversation rows — context, not work — and
# never count toward "work logged" (docs/skill-serving-plan.md §3, the
# zero-work job_complete hard rule).
WORK_EVENT_KINDS = ("progress", "decision", "tool_call", "artifact", "error", "note")

# Session unique-ID (docs/skill-serving-plan.md): exactly 5 alphanumerics, '#',
# exactly 10 alphanumerics. Validated server-side in create_job — malformed IDs
# 422 on the FIRST job call with this regex in the hint, not at handoff.
UNIQUE_ID_RE = re.compile(r"^[A-Za-z0-9]{5}#[A-Za-z0-9]{10}$")

MESSAGE_ROLES = ("user", "assistant")  # P2 conversation mirrors

JOB_STATUSES = ("active", "paused", "handoff", "completed", "failed")

# Reporting surface (docs/reporting-area-plan.md §3): every job is filed for
# exactly one surface. "work" = the work board (every existing job); "reporting"
# = the dedicated reporting surface only — excluded from the board / rail /
# search (one filter point: core/views.py + core/search.py), still fully
# auditable via the job detail view. Server-assigned — never exposed on JobCreate.
SURFACE_WORK = "work"
SURFACE_REPORTING = "reporting"
# AI harness (docs/ai-harness-plan.md §3.2): one chat = one surface-scoped job.
# Same single-filter-point rule as "reporting" — chat jobs stay out of the
# board / rail / search; they live on the harness surface (GET /api/v1/harness/chats).
SURFACE_CHAT = "chat"

class ServiceError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        self.message = message
        super().__init__(message)

class NotFound(ServiceError):
    def __init__(self, what: str = "resource"):
        super().__init__(404, f"{what} not found")

class Forbidden(ServiceError):
    def __init__(self, what: str = "resource"):
        super().__init__(403, f"not your {what}")

def _now() -> datetime:
    return datetime.now(timezone.utc)

def hash_key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()

UNSORTED = "Unsorted"  # reserved container: work with no project yet

def resolve_folder(project: str | None, repo: str | None) -> str:
    """A job's container — single source of truth. Explicit project wins,
    then the repo it touches, else Unsorted."""
    return (project or "").strip() or (repo or "").strip() or UNSORTED

def _check_project_name(name: str) -> str:
    out = (name or "").strip()[:120]
    if out.lower() == "unsorted":
        raise ServiceError(409, "'Unsorted' is reserved — it holds work with no project yet")
    return out
