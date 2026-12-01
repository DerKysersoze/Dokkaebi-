"""SQLAlchemy 2.0 models.

Attribution model (per your spec): every user owns their agents; every agent
owns its jobs; every event belongs to a job — so any action can be traced to
*which user's which agent* produced it.
"""

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def new_id() -> str:
    return str(uuid.uuid4())


class SkillRuleRevision(Base):
    """Append-only history of the server-served rules MD (docs/skill-serving-plan.md).

    Latest row (max `version`) = the CURRENT rules served to every MCP client
    (`get_skill_md` tool, `dokkaebi://skill.md` / `dokkaebi://skill/version`
    resources) and shown in the admin console's Skill-rules section.

    Append-only by design (the project's core principle): saving a new revision
    NEVER mutates old rows — the history IS the audit trail (who changed the
    rules, when, action = created | updated | reset). `actor` is a username
    SNAPSHOT (like token_revocations.revoked_by), so the row survives user
    deletion. Once any revision exists, the DB is the source of truth and the
    repo file (`settings.skill_md_path`) is the SEED / reset source only
    (service layer: DB-first, file-fallback, core/skill_rules.py)."""

    __tablename__ = "skill_rule_revisions"
    __table_args__ = (Index("ix_skill_rule_revisions_version", "version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    version: Mapped[int] = mapped_column(Integer, unique=True)  # 1, 2, 3, ...
    content_md: Mapped[str] = mapped_column(Text)
    version_label: Mapped[str] = mapped_column(String(32), default="")  # from MD frontmatter (e.g. 1.0.0); "" = unlabelled
    action: Mapped[str] = mapped_column(String(16))  # created | updated | reset
    actor: Mapped[str] = mapped_column(String(64))  # username snapshot
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # LEGACY (pre-`tokens`-table): sha256 of the user's single token. The auth
    # fallback that read it was REMOVED 2026-11-29 (docs/auth-redesign-plan.md
    # §5.6) — rows were backfilled into `tokens` (server/main.py
    # `_backfill_tokens`, migration 0013) and the column is no longer written.
    # Kept (nullable) for row compatibility only.
    key_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Admin tier (docs/mockups/admin-area/README.md): deployment-level settings
    # writes + cross-workspace actions require this. v1 is one flag, not RBAC.
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    # Invite-code auth (docs/mockups/invite-codes/README.md): scrypt KDF string
    # (`scrypt$N$r$p$salt$hash`, core/invites.py). NULL = legacy token-only user
    # (open signup / seed script) — those keep authenticating with their token.
    password_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # Set on the bootstrapped admin/admin account until the first
    # POST /api/v1/change-password; login 403s with no token while it is set.
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)

    agents: Mapped[list["Agent"]] = relationship(back_populates="user")


class InviteCode(Base):
    """One-time registration code (docs/mockups/invite-codes/README.md).

    Minted by an admin (users.is_admin). The RAW code is shown exactly once —
    at creation — and only its sha256 (`code_hash`) is stored, the same
    convention as tokens (core/common.py `hash_key`). A code dies the moment it
    is claimed at registration — DISCARD-ON-USE (2026-11-29, the row is
    hard-DELETED in the atomic claim, core/invites.register — the spec: "once
    used, the code is expired and discarded") — or when `expires_at` passes
    (created + DOKKAEBI_INVITE_TTL_DAYS, default 7), whichever comes first.
    `used_at` / `used_by_user_id` survive only for pre-2026-11-29 legacy rows
    (purged by the admin list view). `created_by` is attribution only — any
    admin may list/revoke (deployment tier, like deployment settings)."""

    __tablename__ = "invite_codes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code_hash: Mapped[str] = mapped_column(String(64), index=True)  # sha256 of the raw DOK-… code
    created_by: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)  # NULL = still usable
    used_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TokenRevocation(Base):
    """Audit row for an ADMIN ON-BEHALF token revocation
    (docs/auth-redesign-plan.md §4.4).

    The credential row itself is hard-deleted (credentials die by deletion
    everywhere); this row is the durable record: who (revoked_by = the minting
    admin — `viewed_by` when the action came through the view-as carve-out),
    which token (token_id + username snapshot), why (reason — REQUIRED),
    and via_view_as (was the session a view-as session). The raw token value
    is never stored here (sha256-only convention; the hash is not needed —
    the row is gone)."""

    __tablename__ = "token_revocations"
    __table_args__ = (
        Index("ix_token_revocations_user_id", "user_id"),
        Index("ix_token_revocations_revoked_by", "revoked_by"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    token_id: Mapped[str] = mapped_column(String(36), index=True)  # the revoked token row's id
    user_id: Mapped[str] = mapped_column(String(36), nullable=True)  # owner (survives user deletion without an FK)
    username_snapshot: Mapped[str] = mapped_column(String(64))
    token_type: Mapped[str] = mapped_column(String(16))  # 'mcp' | 'user'
    revoked_by: Mapped[str] = mapped_column(String(36))  # minting admin's user id
    reason: Mapped[str] = mapped_column(Text)  # REQUIRED at revocation time
    via_view_as: Mapped[bool] = mapped_column(Boolean, default=False)
    revoked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PasswordResetOtp(Base):
    """One-time password-reset code (docs/mockups/admin-users/README.md).

    Minted by an admin (users.is_admin) for a specific user. The RAW code is
    shown exactly once — at creation — and only its sha256 (`otp_hash`) is
    stored, the same convention as invite codes (core/invites.py). Redeemed on
    the login screen (username + code in the password field + new password);
    the claim is atomic (conditional UPDATE in core/password_reset.py), so a
    code is usable exactly once and dies at `used_at` or `expires_at`
    (created + DOKKAEBI_OTP_TTL_MINUTES, default 30), whichever comes first.
    `kill_live_tokens` is the admin's choice at mint time: when true, the
    successful reset also purges the user's live tokens — the old dkb_ key dies
    and the one-live-token rule then allows a fresh login with the new password."""

    __tablename__ = "password_reset_otps"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    otp_hash: Mapped[str] = mapped_column(String(64), index=True)  # sha256 of the raw RST-… code
    kill_live_tokens: Mapped[bool] = mapped_column(Boolean, default=True)  # admin's choice at mint
    created_by: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"))  # attribution
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)  # NULL = still usable
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Token(Base):
    """One API credential row.

    `subject_type='user'` — a DASHBOARD SESSION token (password login /
    registration). NON-EXPIRING (`expires_at NULL`); many may coexist; each is
    individually revocable. Valid on the REST surface (server/deps.py refuses
    `mcp` principals — surface separation, docs/auth-redesign-plan.md §8.1).

    `subject_type='mcp'` — an MCP CLIENT token (dashboard MCP panel /
    `POST /api/v1/mcp-tokens`). NON-EXPIRING; many may coexist; revocable by
    the owner (no reason) or an admin ON BEHALF (reason required +
    token_revocations audit row, core/admin_users.revoke_token_on_behalf).
    Valid on the MCP surface only (dokkaebi_mcp/auth.py accepts mcp + agent).

    `subject_type='agent'` — a short-lived token minted from a long-lived
    agent credential (Option B, docs/MCP_guardrails-plan.md Part 6):
    `subject_id` = agents.id, valid on the MCP surface only (REST 403s).

    `subject_type='view_as'` — a 2 h READ-ONLY admin session bound to a target
    workspace; `subject_id` = the minting admin (audit). One whitelisted
    carve-out: the on-behalf token revocation (server/deps.py).

    `expires_at` is enforced at auth time (core/auth_users.authenticate);
    the worker purges expired rows (cleanup only — never security). The
    one-live-token rule, TTL, and rotation were REMOVED 2026-11-29
    (docs/auth-redesign-plan.md §5.6/§7)."""

    __tablename__ = "tokens"
    __table_args__ = (
        Index("ix_tokens_key_hash", "key_hash"),
        Index("ix_tokens_expires_at", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key_hash: Mapped[str] = mapped_column(String(64))  # sha256 of the token
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    subject_type: Mapped[str] = mapped_column(String(16), default="user")  # user | mcp | agent | view_as
    subject_id: Mapped[str | None] = mapped_column(String(36), nullable=True)  # agent_id ('agent') · minting admin ('view_as')
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentCredential(Base):
    """Long-lived agent secret (Marketo `client_secret`, admin-issued; stored
    sha256-only). Mints short-lived agent tokens via `POST /api/v1/oauth/token`
    or in-process for stdio hosts (dokkaebi_mcp.runtime). One active credential
    per agent — rotate = revoke + re-issue (grace handled by the short-lived
    token the host already holds)."""

    __tablename__ = "agent_credentials"
    __table_args__ = (Index("ix_agent_credentials_key_hash", "key_hash"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64), default="")
    key_hash: Mapped[str] = mapped_column(String(64))  # sha256 of the secret
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Agent(Base):
    __tablename__ = "agents"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_agent_user_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(32), default="custom")  # anthropic | openai | ollama | ...
    model: Mapped[str] = mapped_column(String(128), default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped["User"] = relationship(back_populates="agents")


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_user_updated", "user_id", "updated_at"),
        Index("ix_jobs_work_type", "work_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id", ondelete="RESTRICT"), index=True)
    task: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)  # active|paused|handoff|completed|failed
    progress: Mapped[int] = mapped_column(Integer, default=0)
    tokens_in: Mapped[int] = mapped_column(BigInteger, default=0)
    tokens_out: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_usd: Mapped[float] = mapped_column(Numeric(12, 4), default=0)
    repo: Mapped[str] = mapped_column(String(255), default="")
    branch: Mapped[str] = mapped_column(String(255), default="")
    base_sha: Mapped[str] = mapped_column(String(64), default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    # Workflow-aware card (see core/workflows.py + docs/workflow-job-cards.md).
    work_type: Mapped[str | None] = mapped_column(String(32), nullable=True)  # declared kind of work
    fingerprint: Mapped[list | None] = mapped_column(JSON, nullable=True)  # ordered phase runs, kept at O(1) in service._append_event
    # Project folder (docs/project-folders.md): explicit container for the job;
    # resolution is project || repo || "Unsorted".
    project: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    # Reporting surface (docs/reporting-area-plan.md §3): "work" (default, every
    # existing job) or "reporting" — the dedicated reporting surface only, hidden
    # from board/rail/search but fully auditable. Server-assigned (core/common.py).
    surface: Mapped[str] = mapped_column(String(16), default="work", index=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Event(Base):
    """Append-only work log — the source of truth for a job's story."""

    __tablename__ = "events"
    __table_args__ = (Index("ix_events_job_seq", "job_id", "seq"),)

    # Integer (not BigInteger): SQLite only auto-increments INTEGER PKs (rowid alias).
    # 2^31 events is far beyond v1; a Postgres migration can widen it if ever needed.
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)  # per-job sequence
    type: Mapped[str] = mapped_column(String(24))  # system|progress|decision|tool_call|artifact|error|handoff|note
    text: Mapped[str] = mapped_column(Text)
    data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    embedding: Mapped[list | None] = mapped_column(JSON, nullable=True)  # L2-normalized vector (JSON = portable)
    embedded_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ContextSnapshot(Base):
    """Versioned handoff: context.md + diff + digest at a point in time."""

    __tablename__ = "context_snapshots"
    __table_args__ = (UniqueConstraint("job_id", "version", name="uq_snapshot_job_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    context_md: Mapped[str] = mapped_column(Text)
    diff: Mapped[str] = mapped_column(Text, default="")
    diff_truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Summary(Base):
    """Precomputed digest for the at-a-glance board."""

    __tablename__ = "summaries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    scope: Mapped[str] = mapped_column(String(24), default="final")  # handoff | final | periodic
    headline: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    model: Mapped[str] = mapped_column(String(128), default="template")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CodeChange(Base):
    """In-house code review object (our own PRs, no GitHub)."""

    __tablename__ = "code_changes"
    __table_args__ = (UniqueConstraint("job_id", "version", name="uq_code_change_job_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)  # per-job sequence — deterministic "latest" (created_at is second-resolution)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(255))
    base_sha: Mapped[str] = mapped_column(String(64), default="")
    head_sha: Mapped[str] = mapped_column(String(64), default="")
    diff: Mapped[str] = mapped_column(Text, default="")
    diff_truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(24), default="ready")  # ready|changes_requested|approved|rejected|closed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ReviewComment(Base):
    __tablename__ = "review_comments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code_change_id: Mapped[str] = mapped_column(ForeignKey("code_changes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MCPSession(Base):
    """Automatic connection record — one row per MCP client connection.

    Written by the MCP server's session middleware on `initialize`, closed on
    disconnect (stdio) or by the stale-session reaper (long-lived HTTP).
    Exists even when the agent never logs a single tool call — Tier-1
    observability that needs no agent cooperation."""

    __tablename__ = "mcp_sessions"
    __table_args__ = (Index("ix_mcp_sessions_user_started", "user_id", "started_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    client_name: Mapped[str] = mapped_column(String(128), default="")
    client_version: Mapped[str] = mapped_column(String(64), default="")
    protocol_version: Mapped[str] = mapped_column(String(32), default="")
    transport: Mapped[str] = mapped_column(String(16), default="stdio")  # stdio | streamable-http
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    first_job_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # Legacy orphan-sorting column from the project-folders pass; kept for row
    # compatibility (orphan sessions now live in the Admin console, not folders).
    project: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Suppressed in the console/strip ("hide" action) — the record is never deleted.
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)


class MCPSessionEvent(Base):
    """One observed MCP message on a session — the full call log behind the counters.

    Appended server-side by the SessionTracker middleware for every inbound
    message (initialize, tools/list, tools/call, ...), success or failure.
    Tier-1 observability that needs no agent cooperation (docs/session-capture.md P1).
    Ordered by autoincrement id; deleted with its parent session row."""

    __tablename__ = "mcp_session_events"
    __table_args__ = (Index("ix_mcp_sev_sid_id", "session_id", "id"),)

    # Integer PK: SQLite only auto-increments INTEGER PKs (rowid alias) — same note as Event.id.
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("mcp_sessions.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(64))  # initialize | tools/list | tools/call | ...
    tool_name: Mapped[str | None] = mapped_column(String(128), nullable=True)  # for tools/call
    args_digest: Mapped[str | None] = mapped_column(Text, nullable=True)  # truncated JSON of {method, params}
    is_error: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Project(Base):
    """Project-Swarm (docs/project-swarm.md): the metadata layer above the
    free-text `jobs.project` folder string. The name stays the assignment key;
    this row adds the human-set goal (endstate), the acceptable work types, and
    who the project is shared with.

    The goal is human-owned by construction — no agent-facing endpoint exists
    (core/tools.py has no goal/member/summary tools), so "only a human can set
    it" is enforced by endpoint exposure, not a flag."""

    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_project_owner_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))  # unique per owner; must match the jobs.project value
    # The endstate — what must be delivered for the project to count as done.
    goal: Mapped[str | None] = mapped_column(Text, nullable=True)
    goal_set_by: Mapped[str | None] = mapped_column(String(64), nullable=True)  # username
    goal_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    goal_history: Mapped[list] = mapped_column(JSON, default=list)  # [{text, set_by, set_at}] — every version
    # Rename audit (item 1, docs/ui-qol-plan.md): [{from, to, renamed_by, renamed_at}] — every rename
    rename_history: Mapped[list] = mapped_column(JSON, default=list)
    # Acceptable work types (core/workflows.py keys); NULL = all types allowed.
    work_type_allow: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Swarm v2 (docs/swarm-v2.md): container kind — "project" (goal required) or
    # "mutual" (a job bucket, goal-free by design; jobs inside can be shared out
    # to project bubbles via job_links).
    kind: Mapped[str] = mapped_column(String(16), default="project")
    # Board state — human-only transitions (no agent-facing endpoints exist for any
    # of these, same construction as goals): active -> archived | delivered.
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    archived_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Delivered = a HUMAN considers the project done (projects only). Locked state:
    # read-only surface (reports + details), never a merge target, no job moves in.
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    delivered_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Accountability: reopening a delivered project REQUIRES a reason (recorded).
    undelivered_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    undelivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    undelivered_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Merge lineage — audit record of the last merge this circle went through.
    # Kept after unarchive until the circle's next merge supersedes it (Q6).
    merged_into: Mapped[str | None] = mapped_column(String(120), nullable=True)
    merged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    merged_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64))  # username ("imported" for the folder seed)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    members: Mapped[list["ProjectMember"]] = relationship(back_populates="project")
    summaries: Mapped[list["ProjectSummary"]] = relationship(back_populates="project")
    report_feed: Mapped[list["ReportFeed"]] = relationship(back_populates="project")


class JobLink(Base):
    """Swarm v2 shared-work link (docs/swarm-v2.md R3): a job whose HOME is a
    mutual-swarm bucket is LINKED to the project bubbles that use it — the job
    stays in the bucket, the bubble "uses" it. One job can be shared with any
    number of projects.

    Moving the job out of the bucket removes every link ("move breaks links" —
    enforced server-side in core/mcp_sessions.move_job, not just the UI).
    The using side is always a kind="project" row (checked at link time); the
    home side is a mutual bucket (checked at link time)."""

    __tablename__ = "job_links"
    __table_args__ = (
        UniqueConstraint("job_id", "project_id", name="uq_job_link_pair"),
        Index("ix_job_links_project", "project_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    linked_by: Mapped[str] = mapped_column(String(64))  # username — who created the link
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    job: Mapped["Job"] = relationship()
    project: Mapped["Project"] = relationship()


class ProjectMember(Base):
    """Who a project is shared with (docs/project-swarm.md). v1 = marker only —
    pips on the circle, no cross-user data access; the schema is ready for a
    real ACL. The creator is pinned as `owner` (never removable)."""

    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_member"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    username: Mapped[str] = mapped_column(String(64))  # denormalized for pip display (survives rename)
    role: Mapped[str] = mapped_column(String(16), default="member")  # owner | member — v1: no permission difference
    granted_by: Mapped[str] = mapped_column(String(64), default="")
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="members")


class ProjectSummary(Base):
    """Archived project report (docs/project-swarm.md) — one row per generated
    summary (level × window). Append-only by design: there is deliberately no
    delete, so every report stays explainable (who, when, which model, what data)."""

    __tablename__ = "project_summaries"
    __table_args__ = (Index("ix_project_summaries_proj_created", "project_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(16))  # short | medium | detailed | ludicrous
    window: Mapped[str] = mapped_column(String(8), default="1w")  # 1h | 1d | 1w | 1q
    markdown: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(128), default="")  # provider:model | template | structured
    job_count: Mapped[int] = mapped_column(Integer, default=0)  # in-scope jobs at generation time
    event_count: Mapped[int] = mapped_column(Integer, default=0)  # events included
    # Swarm v2 (docs/swarm-v2.md R1c): custom date range — window="custom" when set;
    # scope = jobs with updated_at in [range_from, range_to]. Preset rows stay null.
    range_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    range_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), default="")  # requesting human
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="summaries")


class ReportFeed(Base):
    """Reporting-surface feed (docs/reporting-area-plan.md) — one row per
    AI-summary request. Append-only by design (no delete endpoint), like
    ProjectSummary: the feed is the audit trail of who asked, over what
    timeframe, which agent summarized with which model, and the fed-in result.

    Lifecycle: `requested` → (the agent picks it up) `in_progress` → `fed`
    | `failed` | `stalled` (reaper, phase 4). The `ludicrous` full record
    (source_report_id) is the INPUT the agent's LLM condenses; the fed-in
    headline/details + model/tokens/cost are the OUTPUT (attribution). The
    producing job is surface-scoped (jobs.surface = "reporting"), so the run
    is hidden from the work board but fully auditable.

    `template` is RESERVED for the custom-MD phase (admin-area served MD,
    shared with the skill-sets section) — null/standard in v1.

    Timeframe (decision 6): USER-SELECTED — range_from/range_to are the source
    of truth; `window` is stored as "custom" (the project_summaries convention).
    Smallest span 1 hour, max = all-time of project."""

    __tablename__ = "report_feed"
    __table_args__ = (Index("ix_report_feed_proj_created", "project_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    window: Mapped[str] = mapped_column(String(8), default="custom")  # "custom" — the bounds below are the range
    range_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    range_to: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    level: Mapped[str] = mapped_column(String(16))  # the INPUT level — v1: "ludicrous" (the full record)
    state: Mapped[str] = mapped_column(String(16), default="requested", index=True)  # requested|in_progress|fed|failed|stalled
    requester: Mapped[str] = mapped_column(String(64))  # the human who started it
    source_report_id: Mapped[str] = mapped_column(ForeignKey("project_summaries.id", ondelete="RESTRICT"))  # the ludicrous record used as input → "view full record ↗"
    agent_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("agents.id", ondelete="SET NULL"), nullable=True, index=True
    )  # the MCP agent that performed it (set on feed-in)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)  # the agent's model (attribution)
    producing_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )  # the surface-scoped job that did the work
    headline: Mapped[str | None] = mapped_column(Text, nullable=True)  # set on feed-in
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # {done, in_progress, next, risks}
    tokens_in: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tokens_out: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(Numeric(12, 4), nullable=True)
    template: Mapped[str | None] = mapped_column(String(32), nullable=True)  # RESERVED for the custom-MD phase; v1 = null
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    fed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="report_feed")


class Setting(Base):
    """Scoped setting override (docs/mockups/admin-area/README.md).

    Two tiers, one table:
      user_id IS NULL → deployment-level (admin-managed, affects every workspace)
      user_id set     → that workspace's user-level preference.
    Resolution order: saved override → environment default (core/config.py),
    so ops stays 12-factor; the UI just wins for new work. Worker and MCP
    server re-read at decision time — no cache invalidation needed."""

    __tablename__ = "settings"
    __table_args__ = (UniqueConstraint("key", "user_id", name="uq_setting_key_user"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    key: Mapped[str] = mapped_column(String(64))
    value: Mapped[Any] = mapped_column(JSON)  # JSON column stores bool/int/str uniformly across backends
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class WorkerJob(Base):
    """Portable work queue (the Redis slot in the scale plan). Postgres LISTEN/NOTIFY
    or a polling loop both drive it; swap to Redis Streams when you outgrow it."""

    __tablename__ = "worker_queue"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending|processing|done|failed
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
