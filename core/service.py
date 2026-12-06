"""Domain logic shared by the REST layer, the MCP layer, and the worker.

Contracts:

- Every function takes an authenticated user; every query is scoped to that

  user, so each user only ever sees their own agents and jobs, and every

  record carries the attribution (user → agent → job → event) for the record.

- Callers run these inside `with SessionLocal() as db:` — the session commits

  on clean exit and rolls back on error.

- Durable side-effects (digest generation) are written as rows in worker_queue,

  never fire-and-forget.



This module is a thin re-export layer over the domain modules in this package;

every name it exposes lives in exactly one of: common, helpers, auth_users,

agents, jobs, importers, inference, mcp_sessions, admin, search, code_review,
views, sqlbrowser, projects.

Import from this module (or the domain modules directly) — both work.

"""

import hashlib
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import models as m
from . import workflows as wf
from .transcripts import parse_transcript
from .worklog import WorklogError, derive_session_id, entry_hash, parse_worklog
from . import gateway as gtw
from .config import is_postgres, settings

from .schemas import (
    AgentRegister, CodePropose, CodeReview, Handoff, JobClose, JobCreate,
    JobFail, JobLog, JobMessage, JobStatusUpdate, SearchParams,
)

from .common import EVENT_TYPES
from .common import MESSAGE_ROLES
from .common import JOB_STATUSES
from .common import ServiceError
from .common import NotFound
from .common import Forbidden
from .common import _now
from .common import hash_key
from .auth_users import Principal
from .auth_users import authenticate
from .auth_users import _touch_last_used
from .auth_users import _issue_token
from .auth_users import _purge_user_tokens
from .auth_users import create_user
from .auth_users import login_or_create
from .auth_users import reap_expired_tokens
from .auth_users import issue_session_token
from .auth_users import issue_mcp_token
from .auth_users import list_mcp_tokens
from .auth_users import revoke_mcp_token
from .settings import password_policy
from .settings import harness_models_view
from .credentials import issue_agent_credential
from .credentials import rotate_agent_credential
from .credentials import revoke_agent_credential
from .credentials import list_agent_credentials
from .credentials import mint_agent_token
from .agents import register_agent
from .agents import list_agents
from .agents import _agent_for_user
from .common import UNSORTED
from .common import resolve_folder
from .common import _check_project_name
from .jobs import create_job
from .jobs import _job_for_user
from .jobs import EMBED_BATCH_SIZE
from .jobs import _enqueue_embed
from .jobs import _append_event
from .jobs import log_event
from .jobs import log_message
from .jobs import update_status
from .jobs import handoff
from .jobs import complete_job
from .jobs import fail_job
from .skill_rules import get_skill_md
from .skill_rules import list_revisions
from .skill_rules import read_seed_md
from .skill_rules import reset_to_seed
from .skill_rules import save_rule
from .importers import WORKLOG_STATUSES
from .importers import _worklog_task
from .importers import _existing_worklog_job
from .importers import import_worklog
from .importers import import_transcript
from .importers import _ingest_entries
from .inference import GATEWAY_AGENT_NAME
from .inference import _gateway_session_key
from .inference import _existing_gateway_job
from .inference import gateway_resolve_job
from .inference import gateway_log_call
from .inference import gateway_log_error
from .views import _event_view
from .views import _change_view
from .views import _job_view
from .helpers import _latest_code_change
from .views import _last_summary
from .views import _latest_per_job
from .views import list_jobs
from .views import get_job
from .views import get_context
from .mcp_sessions import mcp_session_view
from .mcp_sessions import open_mcp_session
from .mcp_sessions import note_mcp_activity
from .mcp_sessions import link_session_job
from .mcp_sessions import close_mcp_session
from .mcp_sessions import reap_stale_mcp_sessions
from .mcp_sessions import list_mcp_sessions
from .mcp_sessions import move_job
from .mcp_sessions import set_mcp_session_hidden
from .mcp_sessions import record_mcp_session_event
from .mcp_sessions import mcp_session_event_view
from .mcp_sessions import list_mcp_session_events
from .mcp_sessions import get_mcp_session_owned
from .views import folders_summary
from .reporting import create_ai_summary_request
from .reporting import list_feed
from .reporting import get_feed
from .reporting import feed_view
from .reporting import pending_requests
from .reporting import request_get
from .reporting import feed_submit
from .reporting import reap_stalled_requests
from .reporting import STALE_THRESHOLD_SECONDS
from .reporting import RECORD_MAX
from .reporting import FEED_REQUESTED, FEED_IN_PROGRESS, FEED_FED, FEED_FAILED, FEED_STALLED
# AI harness (docs/ai-harness-plan.md) — Phase 2 loop + chat state
from .harness import HARNESS_AGENT_NAME, MAX_TOOL_ROUNDS, TRASH_TTL_SECONDS
from .harness import chat_key_for
from .harness import harness_resolve_chat
from .harness import harness_mirror_user
from .harness import reconstruct_history
from .harness import harness_log_round
from .harness import stream_chat
from .harness import _stream_turn
from .harness import evidence_answer
from .harness import list_chats
from .harness import get_chat
from .harness import set_chat_state
from .harness import reap_trashed_chats
from .projects import create_project
from .projects import list_projects
from .projects import set_goal
from .projects import set_work_type_allow
from .projects import rename_project
from .projects import add_member
from .projects import remove_member
from .projects import get_project
from .projects import project_view
from .projects import project_for_user
from .projects import member_view
from .projects import summarize_project
from .projects import list_summaries
from .projects import get_summary
from .projects import summary_view
# Swarm v2 (docs/swarm-v2.md) — board state + shared links, all human-only
from .projects import archive_project
from .projects import unarchive_project
from .projects import deliver_project
from .projects import restore_project
from .projects import delete_project
from .projects import link_job
from .projects import unlink_job
from .sqlbrowser import sql_list_tables
from .sqlbrowser import sql_browse_table
from .sqlbrowser import sql_run_query
from .admin import _count
from .admin import overview_rollup
from .search import _like_escape
from .search import _row_dict
from .search import search
from .search import ask
from .code_review import code_propose
from .code_review import code_status
from .code_review import code_review
from .helpers import _enqueue
from .helpers import _truncate_diff
from .helpers import _events_for_job
from .helpers import _template_digest
from .helpers import _template_context_md
# Invite-code auth (docs/mockups/invite-codes/README.md)
from .invites import hash_password
from .invites import verify_password
from .invites import generate_code
from .invites import normalize_code
from .invites import create_invite
from .invites import list_invites
from .invites import revoke_invite
from .invites import register
from .invites import login
from .invites import change_password
from .invites import bootstrap_admin
from .invites import check_password_policy
# Admin user-admin section (docs/mockups/admin-users/README.md)
from .password_reset import generate_otp
from .password_reset import normalize_otp
from .password_reset import create_reset_otp
from .password_reset import reset_password
from .admin_users import list_users
from .admin_users import issue_view_as_token
from .admin_users import revoke_token_on_behalf
from .admin_users import list_token_revocations