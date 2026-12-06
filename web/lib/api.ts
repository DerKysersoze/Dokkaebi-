const API = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8100";

// ---- types (mirrors core/service.py views) ----
export type Ev = { seq: number; type: string; text: string; data: any; at: string };
export type CodeChange = {
  id: string; job_id: string; title: string; diff: string; diff_truncated: boolean;
  status: string; comments: { user: string; text: string; at: string }[]; created_at: string;
};
export type Job = {
  id: string; task: string; status: string; progress: number; repo: string; branch: string;
  user: string; agent: { id: string; name: string; provider: string; model: string };
  headline: string | null; digest_model: string | null; last_event: Ev | null;
  code_change: CodeChange | null; tokens_in: number; tokens_out: number; cost_usd: number;
  created_at: string; updated_at: string; finished_at: string | null;
  // workflow-aware card (docs/workflow-job-cards.md; core/workflows.py)
  work_type: string | null;
  fingerprint: { kind: string; n: number }[];
  facts: { key: string; value: string }[];
  outcome: string | null;
  progress_label: string | null;
  handoff_count: number;
  // project folders (docs/project-folders.md): container for the left rail
  project: string | null; // explicit assignment, if any
  folder: string; // resolved container — never re-resolve client-side
  source?: "live" | "imported"; // P3 provenance (docs/md-worklog-format.md) — MD work-log import vs live reporting
  copied_from?: string | null; // swarm v2: delivery snapshot — copied from this mutual-swarm at delivery (dashed ⇌ border)
};
export type JobDetail = Job & { events: Ev[]; handoff_versions: number[] };
export type Context = {
  job: Job; resume_instructions: string; context_md: string | null; diff: string | null;
  diff_truncated: boolean; snapshot_version: number; last_events: Ev[];
  code_change: CodeChange | null; handoff_chain: { version: number; created_by: string; at: string }[];
};
export type SearchRow = {
  event: Ev; job_id: string; job_task: string; job_status: string;
  agent: string; provider: string; model: string; user: string;
  match?: "text" | "semantic"; score?: number | null;
};
export type AskSource = { job_id: string; user: string; agent: string; seq: number; text: string };
export type AskResult = { answer: string; model: string; sources: AskSource[] };
export type Me = {
  username: string;
  user_id: string;
  is_admin: boolean; // admin tier (docs/mockups/admin-area/README.md) — deployment settings writes
  must_change_password?: boolean; // bootstrapped admin until first change (docs/mockups/invite-codes/README.md)
  viewing_as?: { viewer_username: string } | null; // view-as session (docs/mockups/admin-users/README.md) — banner + exit
  agents: { id: string; name: string; provider: string; model: string }[];
};
// Admin user-admin section (docs/mockups/admin-users/README.md).
export type AdminUserView = {
  id: string;
  username: string;
  is_admin: boolean;
  has_password: boolean; // false = legacy token-only account (a reset sets its first password)
  must_change_password: boolean;
  created_at: string | null;
};
export type ResetOtpTicket = { // raw OTP shown EXACTLY ONCE at mint
  id: string;
  username: string;
  otp: string;
  expires_at: string;
  kill_live_tokens: boolean;
};
export type ViewAsTicket = { // raw view-as token shown EXACTLY ONCE at mint (2 h, read-only)
  username: string;
  token: string;
  expires_at: string;
};
// One-time invite code, as listed for admins (raw codes are shown only once, at mint).
export type InviteCodeView = {
  id: string;
  created_at: string | null;
  expires_at: string | null;
  used_at: string | null;
  used_by: string | null; // username of the registrant, when used
  created_by_id: string;
  status: "active" | "used" | "expired";
};
// One settings row, either tier (core/settings.py views): effective value + provenance.
// `value`/`default` are usually scalar — the `password_policy` row (plan §5.4)
// carries a small object {min_length, require_upper, require_digit, require_symbol}.
export type SettingRow = {
  key: string;
  value: boolean | number | string | Record<string, boolean | number>;
  source: "env" | "saved";
  default: boolean | number | string | Record<string, boolean | number>;
};
// Server-served protocol MD (docs/skill-serving-plan.md) — current view + audit row.
// `source`: "db" = an admin revision exists (source of truth); "file" = the repo
// seed (docs/skill/dokkaebi-skill.md) is being served as fallback.
export type SkillRuleView = {
  version: string;
  revision: number;
  updated: string;
  updated_by: string;
  action: string; // created | updated | reset | seed
  size: number;
  content: string;
  source: "db" | "file";
};
export type SkillRuleHistoryRow = {
  version: string;
  revision: number;
  updated: string;
  updated_by: string;
  action: string;
  size: number;
};
// MCP CLIENT token metadata (docs/auth-redesign-plan.md §4.3) — NON-EXPIRING,
// revocable; keys are stored sha256-only, the raw value is returned exactly
// once at mint and never appears in any list response.
export type McpTokenView = {
  id: string;
  created_at: string | null;
  last_used_at: string | null;
};
// Admin on-behalf token revocation audit (token_revocations table, plan §4.4).
export type TokenRevocationView = {
  id: string;
  token_id: string;
  username: string; // snapshot of the owner's username at revocation time
  token_type: string; // "mcp" | "user"
  revoked_by: string; // minting admin's user id
  revoked_by_username: string | null;
  reason: string; // REQUIRED at revocation time
  via_view_as: boolean; // the action came through the view-as carve-out
  revoked_at: string | null;
};
// Deployment password policy (plan §5.4) — public endpoint, no secrets.
export type PasswordPolicy = {
  min_length: number;
  require_upper: boolean;
  require_digit: boolean;
  require_symbol: boolean;
};
export type AgentCredentialView = {
  agent_id: string;
  agent_name: string;
  has_credential: boolean;
  credential_name: string | null;
  credential_created_at: string | null;
  credential_last_used_at: string | null;
};
export type Overview = {
  db_backend: string;
  counts: { users_total: number; agents: number; jobs: number; sessions_visible: number };
  worker_queue: { pending: number; failed: number };
  api_version: string;
  live_ws_clients: number;
};
export type MCPSession = {
  id: string; client_name: string; client_version: string; protocol_version: string;
  transport: string; started_at: string; ended_at: string | null; last_activity_at: string;
  tool_calls: number; errors: number; first_job_id: string | null;
  // Admin console (docs/mockups/admin-area/README.md): connections live there now
  hidden: boolean;
  orphan: boolean;
  folder: string;
};
// P1 call log — observed MCP messages per connection, recorded server-side with no agent cooperation.
export type MCPSessionCall = {
  id: number; method: string; tool_name: string | null; args_digest: string | null;
  is_error: boolean; duration_ms: number; created_at: string | null;
};
// ---- Project-Swarm (docs/project-swarm.md) — metadata layer over the folder string ----
export type ProjectLevel = "short" | "medium" | "detailed" | "ludicrous";
export type ProjectWindow = "1h" | "1d" | "1w" | "1q";
// ---- Swarm v2 (docs/swarm-v2.md) — container kind, board state, shared links ----
export type ProjectKind = "project" | "mutual";
/** One job as listed inside a circle's full view (core/projects.py project_view). */
export type CircleJob = {
  job_id: string;
  task: string;
  status: string;
  work_type: string | null;
  home: string | null; // circle the job lives in (project | mutual bucket | null=unsorted)
  shared_with: string[]; // project names using this job (set while home is a mutual bucket)
  updated_at: string;
};
/** kind + board state — present on the slim list row AND the full view. */
export type ProjectBoard = {
  kind: ProjectKind;
  archived: boolean;
  archived_by: string | null;
  archived_at: string | null;
  delivered: boolean;
  delivered_by: string | null;
  delivered_at: string | null;
  merged_into: string | null; // set when the circle reached archived via a merge (audit; survives unarchive)
};
/** Accountability tail — only on the full view (GET /projects/{name}). */
export type ProjectAudit = {
  undelivered_by: string | null;
  undelivered_at: string | null;
  undelivered_reason: string | null;
  merged_at: string | null;
  merged_by: string | null;
};
export type Member = {
  username: string;
  role: "owner" | "member";
  granted_by?: string; // present in the full member view; omitted in the slim (folder/list) shape
  granted_at: string;
};
export type GoalHistoryEntry = { text: string | null; set_by: string; set_at: string }; // text=null → goal was cleared
export type ProjectMeta = {
  goal: string | null;
  goal_set_by: string | null;
  goal_set_at: string | null;
  work_type_allow: string[] | null; // null = all work types accepted (soft filter — mismatch flags, never blocks)
  members: Member[];
};
export type ProjectListItem = ProjectMeta & ProjectBoard & {
  name: string;
  job_count: number;
  shared_in_count: number;
  summary_count: number;
  created_at: string;
  updated_at: string;
};
export type ProjectSummaryMeta = {
  id: string; level: ProjectLevel; window: ProjectWindow; model: string;
  job_count: number; event_count: number; created_by: string; created_at: string;
};
export type ProjectSummary = ProjectSummaryMeta & { markdown: string };
// ---- Reporting area (docs/reporting-area-plan.md) — AI-summary delegation ----
// One row of the per-project report feed — `feed_view` (core/reporting.py).
// Append-only, no delete endpoint: requested → in_progress → fed (| failed | stalled).
// `details` is the agent's free dict ({done, in_progress, next, risks}) — typed loose
// (dict, or a JSON string) because the shape is model-authored, not schema-bound.
export type ReportFeedEntry = {
  id: string;
  project_id: string;
  window: string; // "custom" — the range is user-selected (range_from/range_to)
  range_from: string | null;
  range_to: string | null;
  level: string; // "ludicrous" — the input record the model summarized
  state: "requested" | "in_progress" | "fed" | "failed" | "stalled";
  requester: string;
  source_report_id: string | null; // the archived ludicrous record → "view full record ↗"
  agent_id: string | null; // set on feed-in (attribution — resolve via me.agents)
  model: string | null; // e.g. "lmstudio:bionic" — the model that summarized
  producing_job_id: string | null; // the surface-scoped job — hidden from the work board
  headline: string | null; // one sentence (≤ 300)
  details: Record<string, string> | string | null;
  tokens_in: number | null;
  tokens_out: number | null;
  cost_usd: number | null;
  template: string | null; // reserved — custom MD (wired, disabled; later phase)
  created_at: string;
  fed_at: string | null;
};
// POST /projects/{name}/ai-summary 201 — feed_view + the request's provenance.
export type AiSummaryRequestResult = ReportFeedEntry & {
  job_id: string;
  job_surface: string; // "reporting" — the hidden-from-board scope
  source_report: ProjectSummary;
};
export type Project = ProjectMeta & ProjectBoard & ProjectAudit & {
  name: string;
  goal_history: GoalHistoryEntry[];
  jobs: CircleJob[]; // members + shared-in (bucket jobs this project uses) + delivery snapshots
  created_by: string;
  created_at: string;
  updated_at: string;
  summary_count: number;
  latest_summary: ProjectSummaryMeta | null;
};
// The rail is jobs-only — sessions show as board cards (ChatSessions) + the Admin console.
// `project` is present only when a projects row exists (docs/project-swarm.md §3.1).
export type Folder = { name: string; jobs: number; active_jobs: number; project?: ProjectMeta };

// ---- SQL browser (/sql) — read-only, admin-gated (core/sqlbrowser.py) ----
export type SqlColumn = { name: string; type: string; nullable: boolean };
export type SqlTable = { name: string; rows: number; columns: SqlColumn[] };
export type SqlTableDetail = {
  table: string;
  columns: SqlColumn[];
  rows: Record<string, any>[];
  total: number;
  limit: number;
  offset: number;
  truncated: boolean;
};
export type SqlQueryResult = {
  columns: string[];
  rows: Record<string, any>[];
  rowcount: number;
  truncated: boolean;
  duration_ms: number;
};

// ---- AI harness (docs/ai-harness-plan.md) — the /harness chat surface ----
export type HarnessModel = {
  id: string;
  label: string;
  provider: string; // openai-compatible | openai | anthropic
  model: string;
  local: boolean;
  base_url: string;
  key_required: boolean;
  key_configured: boolean;
};
export type HarnessModelsView = {
  models: HarnessModel[];
  chain: string[]; // the `auto` fallback order (entry ids)
  pref: string; // the user's stored pref ("" = auto)
  pref_resolved: string | null;
};
// ---- Provider API keys (docs/models-keys-plan.md) — Models & digests section ----
// WRITE-ONLY by design: the API never returns key material (not even last-4, D6)
// — the GET view carries STATUS only, and both routes are admin-gated (D4).
export type ProviderKeyStatus = { set: boolean; saved: boolean; source: "saved" | "env" | "none" };
export type ProviderKeysView = {
  providers: Record<string, ProviderKeyStatus>;
  encrypted: boolean; // false = plaintext fallback mode (no master key, no writable keyfile)
  updated_at: string | null;
};
export type HarnessChat = {
  id: string;
  key: string; // "chat|<key>" — the job's identity; the client resends the RAW key (strip the prefix — POST /chat rejects "|")
  title: string;
  status: string;
  archived: boolean;
  trashed: boolean;
  trashed_at: string | null;
  delete_in_days: number | null; // the 30-day trash countdown
  model: string; // the last model this chat was sent with ("" or "auto" = the chain) — the picker restores per chat
  project: string; // the project attached to this chat ("" = none) — pinned per chat, restored on open
  tokens_in: number;
  tokens_out: number;
  created_at: string;
  updated_at: string;
  turns?: number;
};
export type HarnessTurn = { seq: number; role: string; text: string; at: string };
export type HarnessTool = {
  seq: number; id: string; name: string; arguments: string; at: string; result_preview?: string;
};
export type HarnessUsage = {
  seq: number; round: number | null; model: string | null;
  prompt: number | null; completion: number | null; total: number | null; at: string;
};
export type HarnessChatDetail = HarnessChat & { turns: HarnessTurn[]; tools: HarnessTool[]; usage: HarnessUsage[] };

// ---- token ----
export function token(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("dokkaebi_token");
}
export function setToken(t: string | null) {
  if (t) localStorage.setItem("dokkaebi_token", t);
  else localStorage.removeItem("dokkaebi_token");
  if (typeof window !== "undefined") location.reload();
}

// ---- view-as session (docs/mockups/admin-users/README.md) ----
// The admin's own token is backed up exactly once (the FIRST enter wins), then
// the view-as token becomes the active credential. "Exit" restores the backup
// and reloads. Refreshing while viewing keeps view-as (the backup survives in
// localStorage) — the banner's Exit is always available.
const VIEWAS_BACKUP = "dokkaebi_viewas_backup";
export function inViewAs(): boolean {
  return typeof window !== "undefined" && !!localStorage.getItem(VIEWAS_BACKUP);
}
export function enterViewAs(t: string, target: string | null = null) {
  if (!localStorage.getItem(VIEWAS_BACKUP)) localStorage.setItem(VIEWAS_BACKUP, token() || "");
  localStorage.setItem("dokkaebi_token", t);
  if (target && typeof window !== "undefined") location.href = target; // e.g. the board
  else location.reload();
}
export function exitViewAs() {
  const backup = localStorage.getItem(VIEWAS_BACKUP) || "";
  localStorage.removeItem(VIEWAS_BACKUP);
  setToken(backup || null); // restore the admin token (reload), or log out if there was none
}

// ---- request ----
// NOTE: no client-side datetime normalization — the API serializes datetimes as ISO 8601
// (FastAPI jsonable_encoder) and every importer writes isoformat() strings; a recursive walk here
// used to rewrite SQLite's space-separated format, but nothing in the tree produces it anymore.
async function req<T>(path: string, opts: RequestInit = {}, auth = true): Promise<T> {
  const r = await fetch(API + path, {
    ...opts,
    headers: {
      "content-type": "application/json",
      ...(auth ? { "X-Dokkaebi-Token": token() || "" } : {}),
      ...(opts.headers || {}),
    },
  });
  if (r.status === 401 && auth) {
    // token is dead (reissued/expired) — drop it and let the UI bounce to login
    if (typeof window !== "undefined") localStorage.removeItem("dokkaebi_token");
    const e: any = new Error("session expired — please log in again");
    e.auth = true;
    throw e;
  }
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  if (r.status === 204) return undefined as T; // No Content (e.g. DELETE member) — no body to parse
  return (await r.json()) as T;
}

export const api = {
  me: () => req<Me>("/api/v1/users/me"),
  // ---- invite-code auth (docs/mockups/invite-codes/README.md) ----
  // login: 401 uniform (unknown user / no password / wrong password) · 403
  // "password change required" (no token issued). No 409 — session tokens
  // coexist (docs/auth-redesign-plan.md §3; the one-live-token rule is gone).
  login: (username: string, password: string) =>
    req<{ username: string; token: string }>(
      "/api/v1/login",
      { method: "POST", body: JSON.stringify({ username, password }) },
      false,
    ),
  register: (username: string, password: string, inviteCode: string) =>
    req<{ username: string; user_id: string; token: string }>(
      "/api/v1/register",
      { method: "POST", body: JSON.stringify({ username, password, invite_code: inviteCode }) },
      false,
    ),
  changePassword: (username: string, currentPassword: string, newPassword: string) =>
    req<{ changed: boolean }>(
      "/api/v1/change-password",
      { method: "POST", body: JSON.stringify({ username, current_password: currentPassword, new_password: newPassword }) },
      false,
    ),
  invites: () => req<{ invites: InviteCodeView[] }>("/api/v1/invites"),
  createInvite: () => req<{ id: string; code: string; expires_at: string }>("/api/v1/invites", { method: "POST" }),
  revokeInvite: (id: string) => req<{ revoked: boolean }>(`/api/v1/invites/${id}`, { method: "DELETE" }),
  // ---- admin user-admin section (docs/mockups/admin-users/README.md) ----
  adminUsers: () => req<{ users: AdminUserView[] }>("/api/v1/admin/users"),
  // one-time OTP, shown once; killLiveTokens toggle stored on the code (default true)
  createResetOtp: (userId: string, killLiveTokens: boolean) => req<ResetOtpTicket>(`/api/v1/admin/users/${userId}/password-reset`, { method: "POST", body: JSON.stringify({ kill_live_tokens: killLiveTokens }) }),
  // read-only view-as token (2 h), shown once
  createViewAs: (userId: string) => req<ViewAsTicket>(`/api/v1/admin/users/${userId}/view-as`, { method: "POST" }),
  adminUserSettings: (userId: string) => req<{ username: string; settings: SettingRow[] }>(`/api/v1/admin/users/${userId}/settings`),
  adminUserCredentials: (userId: string) => req<{ username: string; credentials: AgentCredentialView[] }>(`/api/v1/admin/users/${userId}/credentials`),
  revokeAdminUserCredential: (userId: string, agentId: string) => req<{ ok: boolean }>(`/api/v1/admin/users/${userId}/agents/${agentId}/credentials`, { method: "DELETE" }),
  // login-screen redemption (public — the OTP goes in the password field)
  resetPassword: (username: string, otp: string, newPassword: string) =>
    req<{ changed: boolean }>(
      "/api/v1/reset-password",
      { method: "POST", body: JSON.stringify({ username, otp, new_password: newPassword }) },
      false,
    ),
  jobs: (params = "") => req<{ jobs: Job[] }>(`/api/v1/jobs?limit=100${params}`),
  job: (id: string) => req<JobDetail>(`/api/v1/jobs/${id}?limit=500`),
  folders: () => req<{ folders: Folder[] }>("/api/v1/folders"),
  moveJob: (id: string, project: string) =>
    req<{ id: string; project: string | null; folder: string }>(`/api/v1/jobs/${id}/move`, {
      method: "POST",
      body: JSON.stringify({ project }),
    }),
  // Human close path (orphaned / long-running jobs): same service as MCP job_complete / job_fail
  // (core/jobs.py complete_job / fail_job). summary_note / reason optional; closed jobs are
  // irreversible (409 on further work).
  completeJob: (id: string, summaryNote = "") =>
    req<{ status: string }>(`/api/v1/jobs/${id}/complete`, {
      method: "POST",
      body: JSON.stringify({ summary_note: summaryNote }),
    }),
  failJob: (id: string, reason = "") =>
    req<{ status: string }>(`/api/v1/jobs/${id}/fail`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  // ---- Project-Swarm (docs/project-swarm.md) — human-only: goals, sharing, reports ----
  // The canvas unions folders (jobs-derived) with projects (metadata): a 0-job project
  // exists before work is assigned, so it is invisible via /folders and must come from here.
  listProjects: () => req<{ projects: ProjectListItem[] }>("/api/v1/projects"),
  // kind: "project" (goal required) | "mutual" (goal rejected). Q5: replace, never clear.
  createProject: (payload: { name: string; kind?: ProjectKind; goal?: string; work_type_allow?: string[] | null }) =>
    req<Project>("/api/v1/projects", { method: "POST", body: JSON.stringify(payload) }),
  projectDetail: (name: string) => req<Project>(`/api/v1/projects/${encodeURIComponent(name)}`),
  // PATCH semantics: only the keys present in the payload change (model_fields_set);
  // goal:"" clears the goal; work_type_allow:null resets to all types;
  // name renames the circle (cascades jobs.project + merged_into; audit in rename_history).
  patchProject: (name: string, payload: { name?: string; goal?: string; work_type_allow?: string[] | null }) =>
    req<Project>(`/api/v1/projects/${encodeURIComponent(name)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  addMember: (name: string, username: string) =>
    req<Member>(`/api/v1/projects/${encodeURIComponent(name)}/members`, {
      method: "POST",
      body: JSON.stringify({ username }),
    }),
  removeMember: (name: string, username: string) =>
    req<void>(`/api/v1/projects/${encodeURIComponent(name)}/members/${encodeURIComponent(username)}`, {
      method: "DELETE",
    }),
  // R1c/Q7: preset window OR a custom range (from/to ISO). Both sent -> custom wins.
  summarize: (name: string, level: ProjectLevel, window?: ProjectWindow, range?: { from?: string | null; to?: string | null }) =>
    req<ProjectSummary>(`/api/v1/projects/${encodeURIComponent(name)}/summarize`, {
      method: "POST",
      body: JSON.stringify({
        level,
        ...(window ? { window } : {}),
        ...(range?.from ? { range_from: range.from } : {}),
        ...(range?.to ? { range_to: range.to } : {}),
      }),
    }),
  summaries: (name: string, limit = 20) =>
    req<{ summaries: ProjectSummaryMeta[] }>(`/api/v1/projects/${encodeURIComponent(name)}/summaries?limit=${limit}`),
  summaryGet: (name: string, id: string) =>
    req<ProjectSummary>(`/api/v1/projects/${encodeURIComponent(name)}/summaries/${id}`),

  // ---- Reporting area (docs/reporting-area-plan.md) — AI-summary delegation ----
  // The user's MCP agent does the summarizing (its own LLM, no API key in the
  // worker): the request is pulled from report_requests_pending, the ludicrous
  // record condensed, and report_feed_submit feeds the summary back. The
  // producing job is surface-scoped — hidden from the work board, auditable
  // via the job detail view. "Start" never blocks (async, decision 2).
  aiSummary: (name: string, opts: { range_from: string; range_to: string; agent_id?: string }) =>
    req<AiSummaryRequestResult>(`/api/v1/projects/${encodeURIComponent(name)}/ai-summary`, {
      method: "POST",
      body: JSON.stringify({
        range_from: opts.range_from, // ISO 8601 — user-selected timeframe (smallest span 1 h)
        range_to: opts.range_to,
        ...(opts.agent_id ? { agent_id: opts.agent_id } : {}),
      }),
    }),
  reportFeed: (name: string, limit = 50) =>
    req<{ feed: ReportFeedEntry[] }>(`/api/v1/projects/${encodeURIComponent(name)}/report-feed?limit=${limit}`),
  reportFeedGet: (name: string, id: string) =>
    req<ReportFeedEntry & { source_report: ProjectSummary | null }>(
      `/api/v1/projects/${encodeURIComponent(name)}/report-feed/${id}`,
    ),

  // ---- Swarm v2 (docs/swarm-v2.md) — board state, shared links, hard delete ----
  // Archive a circle (active -> archived); optional merged_into records a merge
  // into a same-kind active target (project->project, mutual->mutual; Q2).
  archiveProject: (name: string, merged_into?: string | null) =>
    req<Project>(`/api/v1/projects/${encodeURIComponent(name)}/archive`, {
      method: "POST",
      body: JSON.stringify(merged_into ? { merged_into } : {}),
    }),
  unarchiveProject: (name: string) =>
    req<Project>(`/api/v1/projects/${encodeURIComponent(name)}/unarchive`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  // Human-only: projects only. Shared bucket jobs are COPIED IN as a snapshot;
  // originals stay in their buckets. Delivered = locked (no moves in, no job create).
  deliverProject: (name: string) =>
    req<Project>(`/api/v1/projects/${encodeURIComponent(name)}/deliver`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  // Human-only: a REASON (>=5 chars) is required and recorded with who/when.
  // Reverts the delivery snapshot (copies removed, originals' links re-established).
  restoreProject: (name: string, reason: string) =>
    req<Project>(`/api/v1/projects/${encodeURIComponent(name)}/restore`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  // HARD DELETE (archived state is the safety gate — 409 otherwise). Work is kept:
  // job cards return to the unsorted tray; shared links + archived reports removed.
  deleteProject: (name: string) =>
    req<{ deleted: string }>(`/api/v1/projects/${encodeURIComponent(name)}`, { method: "DELETE" }),
  // Shared links (R3/Q1): job home must be a mutual bucket, target must be
  // kind=project, delivered targets locked (409). Idempotent. 204 unlink (404 none).
  linkJob: (jobId: string, name: string) =>
    req<{ job_id: string; project: string; linked_by: string; linked_at: string }>(
      `/api/v1/jobs/${jobId}/links/${encodeURIComponent(name)}`,
      { method: "POST", body: JSON.stringify({}) },
    ),
  unlinkJob: (jobId: string, name: string) =>
    req<void>(`/api/v1/jobs/${jobId}/links/${encodeURIComponent(name)}`, { method: "DELETE" }),

  context: (id: string) => req<Context>(`/api/v1/jobs/${id}/context?last_events=100`),
  review: (changeId: string, action: string, comment: string) =>
    req<{ status: string }>(`/api/v1/code/${changeId}`, {
      method: "PATCH",
      body: JSON.stringify({ action, comment }),
    }),
  sessions: (limit = 25) => req<{ sessions: MCPSession[] }>(`/api/v1/sessions?limit=${limit}`),
  sessionCalls: (id: string, limit = 100) =>
    req<{ calls: MCPSessionCall[] }>(`/api/v1/sessions/${id}/calls?limit=${limit}`),

  // ---- Admin console (docs/mockups/admin-area/README.md; server/main.py) ----
  // (the Connections · MCP-sessions panel was removed from the console —
  //  2026-12-06; the /api/v1/admin/sessions routes remain for API clients)
  overview: () => req<Overview>("/api/v1/admin/overview"),

  // two-tier settings — `null` resets a key to its env default (row deleted)
  mySettings: () => req<{ settings: SettingRow[] }>("/api/v1/settings"),
  putMySettings: (payload: Record<string, boolean | number | string | null>) =>
    req<{ settings: SettingRow[] }>("/api/v1/settings", { method: "PUT", body: JSON.stringify(payload) }),
  adminSettings: () => req<{ settings: SettingRow[] }>("/api/v1/admin/settings"),
  // `password_policy` is the object-valued row (plan §5.4) — partial objects
  // accepted server-side (omitted keys → defaults, core/settings.py).
  putAdminSettings: (payload: Record<string, boolean | number | string | Record<string, boolean | number> | null>) =>
    req<{ settings: SettingRow[] }>("/api/v1/admin/settings", { method: "PUT", body: JSON.stringify(payload) }),

  // ---- provider API keys (docs/models-keys-plan.md) — Models & digests section ----
  // Status only on GET (never values); PUT sets a key (string) or clears it (null → env fallback).
  providerKeys: () => req<ProviderKeysView>("/api/v1/admin/provider-keys"),
  putProviderKeys: (payload: Record<string, string | null>) =>
    req<ProviderKeysView>("/api/v1/admin/provider-keys", { method: "PUT", body: JSON.stringify(payload) }),
  // The $0 models-list ping (decision D5) — proves the effective key works.
  testProviderKey: (provider: string) =>
    req<{ ok: boolean; detail: string }>(`/api/v1/admin/provider-keys/${provider}/test`, { method: "POST" }),

  // ---- skill rules (docs/skill-serving-plan.md) — the server-served protocol MD ----
  // READABLE by every workspace; writes are admin tier (append-only revisions).
  skillRules: () => req<SkillRuleView>("/api/v1/admin/skill-rules"),
  putSkillRules: (content_md: string) =>
    req<SkillRuleView>("/api/v1/admin/skill-rules", { method: "PUT", body: JSON.stringify({ content_md }) }),
  resetSkillRules: () => req<SkillRuleView>("/api/v1/admin/skill-rules/reset", { method: "POST" }),
  skillRulesHistory: (limit = 20) => req<{ history: SkillRuleHistoryRow[] }>(`/api/v1/admin/skill-rules/history?limit=${limit}`),

  // ---- SQL browser (/sql) — read-only, admin-gated ----
  sqlTables: () => req<{ tables: SqlTable[] }>("/api/v1/sql/tables"),
  sqlTable: (name: string, limit = 50, offset = 0) =>
    req<SqlTableDetail>(`/api/v1/sql/tables/${encodeURIComponent(name)}?limit=${limit}&offset=${offset}`),
  sqlQuery: (sql: string, limit = 100) =>
    req<SqlQueryResult>("/api/v1/sql/query", {
      method: "POST",
      body: JSON.stringify({ sql, limit }),
    }),

  // ---- MCP tokens (docs/auth-redesign-plan.md §4.3) — the raw key is
  // returned EXACTLY ONCE at mint; lists are metadata only.
  mcpTokens: () => req<{ tokens: McpTokenView[] }>("/api/v1/mcp-tokens"),
  createMcpToken: () => req<{ token: string }>("/api/v1/mcp-tokens", { method: "POST" }),
  revokeMcpToken: (id: string) => req<{ ok: boolean }>(`/api/v1/mcp-tokens/${id}`, { method: "DELETE" }),
  // ---- admin on-behalf token revocation (plan §4.4) — reason REQUIRED;
  // from a view-as session the target must be the workspace being viewed.
  adminRevokeUserToken: (userId: string, tokenId: string, reason: string) =>
    req<{ revoked: boolean; token_id: string; reason: string; via_view_as: boolean; revoked_by: string }>(
      `/api/v1/admin/users/${userId}/tokens/${tokenId}`,
      { method: "DELETE", body: JSON.stringify({ reason }) },
    ),
  adminTokenRevocations: (userId: string) =>
    req<{ username: string; revocations: TokenRevocationView[] }>(`/api/v1/admin/users/${userId}/token-revocations`),
  // public (no auth) — the login screen shows the requirement as a hint
  passwordPolicy: () => req<{ policy: PasswordPolicy }>("/api/v1/password-policy", {}, false),
  search: (query: string) =>
    req<{ results: SearchRow[] }>("/api/v1/search", {
      method: "POST",
      body: JSON.stringify({ query, limit: 20 }),
    }),
  query: (question: string) =>
    req<AskResult>("/api/v1/query", {
      method: "POST",
      body: JSON.stringify({ question }),
    }),

  // ---- AI harness (docs/ai-harness-plan.md) — the /harness chat surface ----
  // The picker's one read: provisioned entries (never keys) + the auto chain + pref.
  harnessModels: () => req<HarnessModelsView>("/api/v1/harness/models"),
  // The rail in one read: active chats + the collapsible archived group + the
  // trash group below it (each chat carries `archived` / `trashed` /
  // `delete_in_days` — the 30-day countdown the trash chip shows).
  harnessChats: () => req<{ chats: HarnessChat[] }>("/api/v1/harness/chats"),
  // One thread: turns + tool chips (with result previews) + per-round usage —
  // everything reconstructed from the chat job's event log (event log = truth).
  harnessChat: (id: string) => req<HarnessChatDetail>(`/api/v1/harness/chats/${id}`),
  // The locked mockup's rail actions: archive | restore | trash.
  harnessChatAction: (id: string, action: "archive" | "restore" | "trash") =>
    req<HarnessChat>(`/api/v1/harness/chats/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ action }),
    }),
};

/** One SSE line → an event object (the route's contract: `data: {json}` … `data: [DONE]`). */
function sseEvents(chunk: string): { events: any[]; rest: string } {
  const events: any[] = [];
  let rest = chunk;
  let i: number;
  while ((i = rest.indexOf("\n\n")) !== -1) {
    const frame = rest.slice(0, i);
    rest = rest.slice(i + 2);
    for (const line of frame.split("\n")) {
      const l = line.trim();
      if (!l.startsWith("data: ")) continue;
      const p = l.slice(6);
      if (p === "[DONE]") return { events, rest };
      try {
        events.push(JSON.parse(p));
      } catch {
        /* protocol noise — keep reading */
      }
    }
  }
  return { events, rest };
}

/**
 * POST /api/v1/harness/chat — one user turn, streamed (SSE).
 * Events (the route's contract, stable for the UI): `chat` (first — the resolved
 * chat identity) · `model` · `delta` · `tool` / `tool_done` · `usage` · `warn`
 * · `error` · `done` (always last, with `finish`). Loud 400/409 arrive as a
 * thrown Error BEFORE any event (the route resolves before streaming).
 */
export async function harnessStreamChat(
  payload: { chat_key: string; message: string; model: string; project?: string },
  onEvent: (ev: any) => void,
  signal?: AbortSignal,
): Promise<void> {
  const r = await fetch(API + "/api/v1/harness/chat", {
    method: "POST",
    signal,
    headers: {
      "content-type": "application/json",
      "X-Dokkaebi-Token": token() || "",
    },
    body: JSON.stringify(payload),
  });
  if (r.status === 401) {
    if (typeof window !== "undefined") localStorage.removeItem("dokkaebi_token");
    const e: any = new Error("session expired — please log in again");
    e.auth = true;
    throw e;
  }
  if (!r.ok) {
    let detail = "";
    try {
      detail = await r.text();
    } catch {
      /* no body */
    }
    const e: any = new Error(`${r.status} ${detail}`.trim());
    e.http = r.status;
    throw e;
  }
  const ct = r.headers.get("content-type") || "";
  if (!ct.includes("text/event-stream") || !r.body) {
    throw new Error("unexpected response from the harness — expected a stream");
  }
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    const { events, rest } = sseEvents(buf);
    buf = rest;
    for (const ev of events) onEvent(ev);
  }
  // flush a trailing frame (no final blank line)
  const { events } = sseEvents(buf + "\n\n");
  for (const ev of events) onEvent(ev);
}

export function wsUrl(): string {
  return API.replace(/^http/, "ws") + "/ws?token=" + encodeURIComponent(token() || "");
}
