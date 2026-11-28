"""Shared primitives: errors, time helper, hashing, folder resolution and constants."""

import hashlib
from datetime import datetime, timezone

EVENT_TYPES = ("system", "progress", "decision", "tool_call", "artifact", "error", "handoff", "note", "message")

MESSAGE_ROLES = ("user", "assistant")  # P2 conversation mirrors

JOB_STATUSES = ("active", "paused", "handoff", "completed", "failed")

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
