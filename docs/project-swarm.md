# Project-Swarm — goals, sharing pips, the swarm-card, multi-level reports

> Status: **delivered — all 7 phases implemented + verified** · 2026-11-24 → 2026-11-25 · session `V3Gb9#FegMIwjmvP`
> Extends the swarm view ([swarm concepts](mockups/swarm-concepts/README.md)) and builds
> on the project-folders model ([project-folders.md](project-folders.md)).
>
> The free-text `jobs.project` string **stays the assignment key**. This feature adds a
> metadata + reporting layer around it: goals (endstates), work-type filters, sharing
> markers, an expanded detail window, and archived multi-level reports.

## 1. Decisions (user-confirmed 2026-11-24)

| # | Question | Decision |
|---|----------|----------|
| 1 | Sharing scope | **Pips + stored members, no cross-user access.** Members are stored and rendered as pips; each user still only sees their *own* jobs (v1 marker, not ACL). Schema is built so a real ACL can be layered on later. |
| 2 | Endstate | **Free-text goal**, human-set + logged (who/when + full change history). Agents can never write it — the endpoints are deliberately **not** in the MCP toolset. No approval state machine in v1. |
| 3 | Swarm-card trigger | **Explicit “open” button** on the circle. Single click keeps its current select/focus behavior (drag + dim + auto-scroll). |
| 4 | Reports | **On-demand generation, everything archived.** Every generated report is persisted and browsable later. No delete (accountability). |
| 5 | Work-type filter | **Soft flag.** Assignment is always allowed; jobs whose `work_type` isn’t in the allow-list get an amber mismatch badge; all jobs stay listed. |

Design principle throughout: **accountability** — every human-set field records
*who + when*, every report records *who requested it + which model + what data went in*.

---

## 2. Data model

### 2.1 `projects`

| column | type | notes |
|---|---|---|
| `id` | String(36) PK | uuid (`new_id()`) |
| `owner_id` | FK → `users.id` CASCADE, indexed | the workspace owner (one workspace per user); `name` is unique **per owner** |
| `name` | String(120), unique per owner | must match the `jobs.project` value; `"Unsorted"` rejected (existing `_check_project_name`) |
| `goal` | Text, NULL | the free-text endstate (“deliver an artifact: an .xlsx with the Costco hotdog price”) |
| `goal_set_by` | String(64), NULL | username of the human who set the current goal |
| `goal_set_at` | DateTime(tz), NULL | |
| `goal_history` | JSON, default `[]` | `[{text, set_by, set_at}]` — **append-only log of every goal state set** (create + each change; clears recorded with `text: null`). The old goal is never re-appended on replacement |
| `work_type_allow` | JSON, NULL | list of `WORKFLOWS` keys; `NULL` = all types allowed |
| `created_by` | String(64) | username |
| `created_at` / `updated_at` | DateTime(tz) | `updated_at` onupdate |

### 2.2 `project_members`

| column | type | notes |
|---|---|---|
| `id` | String(36) PK | |
| `project_id` | FK → `projects.id` ON DELETE CASCADE, indexed | |
| `user_id` | FK → `users.id` ON DELETE CASCADE, indexed | user must exist |
| `username` | String(64) | denormalized for pip display (survives user rename/delete) |
| `role` | String(16) | `owner` (creator, pinned) or `member` — no permission difference in v1 |
| `granted_by` | String(64) | username who added them |
| `granted_at` | DateTime(tz) | |
| — | UNIQUE (`project_id`, `user_id`) | |

### 2.3 `project_summaries` (the report archive)

| column | type | notes |
|---|---|---|
| `id` | String(36) PK | |
| `project_id` | FK → `projects.id` ON DELETE CASCADE, indexed | |
| `level` | String(16) | `short` \| `medium` \| `detailed` \| `ludicrous` |
| `window` | String(8) | `1h` \| `1d` \| `1w` \| `1q` (column named `window` to avoid shadowing Python’s `range` builtin) |
| `markdown` | Text | the report body |
| `model` | String(128) | `provider:model`, or `template` (offline fallback), or `structured` (ludicrous dump) |
| `job_count` | Integer | in-scope jobs at generation time |
| `event_count` | Integer | events included at generation time |
| `created_by` | String(64) | requesting human |
| `created_at` | DateTime(tz), indexed (`project_id`, `created_at`) | newest-first lookups |

### 2.4 Migration `0009_project_swarm.py` (alembic record)

1. Create the three tables (`0007`/`0008` are taken — the next free number).
2. **Seed** `projects` from existing folders, one row per (user, folder):
   `SELECT DISTINCT user_id, project FROM jobs WHERE project IS NOT NULL AND project <> '' AND project <> 'Unsorted'`
   → rows with `owner_id=user_id`, `created_by="imported"`, `goal=NULL`, `work_type_allow=NULL`.
3. **No `jobs` schema change** — the string key is untouched; lookups join on name.
4. No backfill of members or summaries.

> Live schema path: like `0008`, the tables are actually created by
> `Base.metadata.create_all` at server startup (`server/main.py`), with an
> **idempotent startup seed** (`_seed_projects`) so the two paths stay
> consistent. The alembic file is the formal record.

---

## 3. API (base `/api/v1`, all human-PAT authed)

> **Human-only by construction:** none of these endpoints are exposed in
> `core/tools.py` (the MCP toolset). Agents create/log jobs; only humans define goals,
> share, and request reports.

### 3.1 `GET /folders` (extended — existing endpoint)

Each folder object gains an optional `project` object **only when a `projects` row
exists** (so existing clients are unaffected):

```json
{
  "name": "Dokkaebi DEV", "jobs": 3, "active_jobs": 1,
  "project": {
    "goal": "…", "goal_set_by": "bionic", "goal_set_at": "2026-11-24T23:00:00Z",
    "work_type_allow": null,
    "members": [{ "username": "bionic", "role": "owner", "granted_at": "…" }]
  }
}
```

The swarm canvas keeps its single fetch; pips/goal/filter all come from here.

### 3.2 `GET /projects` — list (meta only)

All projects for this user, alphabetical. Each row: `name`, `goal`,
`goal_set_by/at`, `work_type_allow`, `members[]`, `summary_count`,
`created_at`, `updated_at` — **no `goal_history`, no markdown**.

Why: `/folders` is jobs-derived, so a project with **zero jobs never appears
there** — but a project is created *before* work exists (create → goal → drag
cards in). The swarm canvas draws the **union** of `folders ∪ projects`, and
the create form lists these names for collision awareness.

### 3.3 `POST /projects` — create

```json
{ "name": "Hotdog Price Watch",
  "goal": "Deliver an artifact: an .xlsx containing the price of a hotdog from Costco",
  "work_type_allow": ["data", "research"] }
```

- `201` → full project view (incl. `members` — creator auto-added as `owner`).
- `409` `{"detail":"project exists"}` → UI switches to **attach mode** (just
  `moveJob` into the existing folder; no metadata written).
- `400` on empty/`"Unsorted"` name, or unknown `work_type` keys.
- `goal` optional (a project can exist without a goal — the swarm-card shows
  “no goal set” + inline setter).

### 3.4 `PATCH /projects/{name}` — update goal / filter

```json
{ "goal": "revised goal text", "work_type_allow": ["code"] }
```

- Appends the **previous** goal to `goal_history`, then sets
  `goal` / `goal_set_by` (current user) / `goal_set_at`.
- `work_type_allow: null` clears the filter (back to all types).
- `404` if the project doesn’t exist. `goal` max length 4000.

### 3.5 Members

| endpoint | body | success | errors |
|---|---|---|---|
| `POST /projects/{name}/members` | `{"username": "swarm-tester"}` | `201` member view | `404` unknown user · `409` already a member |
| `DELETE /projects/{name}/members/{username}` | — | `204` | `409` not a member · `403` owner is pinned |

### 3.6 `GET /projects/{name}` — full detail

Project fields + `members[]` + `summary_count` + latest summary meta (no markdown).

### 3.7 `POST /projects/{name}/summarize` — generate + archive

```json
{ "level": "detailed", "window": "1w" }
```

- **Scope:** jobs whose resolved folder == `name` **and** `updated_at >= now − window`
  (activity in the window). The report header states `N of M jobs active in window`.
- **Engine per level** — see §5. Synchronous, ~30 s budget; the UI shows a spinner.
- `200` → the summary row **including `markdown`**. **Always persisted** (the archive).
- All LLM providers down → deterministic `template` report (same structure, ranked
  facts, `model: "template"`), still archived. Never a bare error.

### 3.8 Archive

- `GET /projects/{name}/summaries?limit=20` → newest-first meta list (no markdown).
- `GET /projects/{name}/summaries/{id}` → full row incl. `markdown`.
- **No delete endpoint** — the archive is append-only by design.

---

## 4. Surface (web)

### 4.1 Circle changes (swarm canvas)

- **Pips** — up to 3 initial-bubbles + a `+N` bubble, hugging the circle label’s
  bottom-right; rendered only when `members.length > 0`. Tooltip:
  `shared with bionic, nic (owner)`.
- **Shared trait** — the existing double-ring / conic-edge treatment (currently the
  manual preview toggle) becomes **data-driven**: `members.length > 1` → on. The
  preview toggle in the tray footer is removed (it was a stand-in for this).
- **Open button** — a small `⤢ open` chip rendered inside the circle wrapper (below
  the label) so it moves with the circle; `onPointerDown`/`onClick` stop propagation
  (no drag, no select) and open the swarm-card.
- **Unchanged:** single click = select + focus (scale, dim siblings, auto-scroll);
  chips keep their own click → `JobPopup`.

### 4.2 Create-project form (the dashed circle)

Trigger: **drop a job** onto the dashed circle (today’s flow) *or* **click the
dashed circle** (new — creates without attaching a job). Form:

1. **Name** — pre-filled (`""` if clicked; the dropped job’s context shown as a hint).
   Existing project names listed for collision awareness.
2. **Goal (endstate)** — textarea, placeholder: *“what must be delivered for this
   project to count as done?”* Optional but strongly encouraged; the card badges it
   **“human-approved goal”** with `set by · when` once set.
3. **Acceptable work types** — 10 chips (the `WORKFLOWS` keys) with an **All** state;
   default **All**. Selective = only listed types are expected (mismatches flagged,
   never blocked — decision 5).
4. **Submit** → `POST /projects` → (if a job was dropped) `POST /jobs/{id}/move` →
   refresh. On `409`: inline switch to attach mode — “`{name}` exists → **attach this
   job** / use a different name”.

### 4.3 `SwarmCard` — the detail window (new component)

Centered modal: ~860 px wide, `max-h: 85vh`, internal scroll, dark theme,
backdrop-blur, closes on `Esc` / backdrop / `✕`. Sections top→bottom:

1. **Header** — project name · pips · `shared` badge · `N jobs (M active)` · `✕`.
2. **Goal** — goal text, or *“no goal set — set one below”*; **“human-approved goal”
   shield badge** + `set by {user} · {when}`; **edit goal** inline (textarea + save →
   `PATCH`). Goal change history visible as a collapsible “history” list
   (`goal_history`).
3. **Acceptable work types** — chips (All or the allow-list); inline edit (toggle
   chips → save → `PATCH`).
4. **Time-frame lens** — segmented control `1h | 1d | 1w | 1q` (default `1w`).
   Scopes **both** the job list below (client-side filter on `updated_at`) and the
   default window for summary generation.
5. **Jobs** — every job in the project (within the lens), each row: work-type icon,
   task, status dot, `updated ago`, agent, cost; **amber ⚠ “outside filter” badge**
   when `work_type ∉ allow-list`; row click → existing `JobPopup`; “move out” via the
   popup’s existing move select. Empty state: “no work here yet — drag cards in”.
6. **Reports** — level control `short | medium | detailed | ludicrous` + **Generate**
   (uses the current lens as `window`). Loading state (LLM can take a few seconds).
   Rendered markdown below. **Past reports** list (level · window · model · by ·
   when) — click to load any archived report inline. No delete.

### 4.4 Files touched (web)

| file | change |
|---|---|
| `web/lib/api.ts` | `Project`, `Member`, `ProjectSummary` types + `listProjects`, `createProject`, `patchProject`, `addMember`, `removeMember`, `projectDetail`, `summarize`, `summaries`, `summaryGet`; `Folder` gains optional `project` |
| `web/components/swarm/SwarmView.tsx` | pips + data-driven shared trait + open button on circle; create form extended (goal + work-type chips); preview toggle removed |
| `web/components/swarm/SwarmCard.tsx` | **new** — the window (goal, filter, lens, jobs, reports + archive) |
| `web/lib/workflows.ts` | reuse `WORKFLOW_META` for chips/icons (no change expected) |

---

## 5. Summary engines (the 4 levels)

Common prompt preamble (short/medium/detailed):

> You are summarizing AI-agent work inside a Dokkaebi project for a human who needs to
> understand what has been done toward the project’s goal. Use ONLY the provided data.
> Be honest about what was NOT done. Reference jobs as `(job·{short_id})`.

Evidence block (all levels): project goal (+history), window, then per in-scope job:
`task, work_type, status, progress, outcome/headline, agent, cost, tokens, created/
updated/finished`, plus that job’s events in the window (`seq · type · text`, data
summarized), capped per job to keep the prompt bounded (short: 5 events/job ·
medium: 15 · detailed: 40).

| level | intent | shape | max_tokens |
|---|---|---|---|
| **short** | 10-second glance | ≤ 80 words: goal · headline outcomes · status · next | ~300 |
| **medium** | end-of-day read | ~250 words: goal; what was done (grouped by work type); artifacts/outcomes; blockers; next; an explicit **“not yet”** list | ~700 |
| **detailed** | working review | ~600 words: per-job sections (what happened, evidence from events, outcome, cost); cross-job themes; window timeline; **goal-coverage verdict** (met / partial / not started, with reasons); risks + open questions | ~1600 |
| **ludicrous** | the full record | **No LLM** — deterministic structured report (`model: "structured"`): project metadata + goal history + members; then **every** in-scope job with all fields; then the **complete event log** (seq, type, text, data JSON) in chronological order; handoff snapshots; MCP sessions. All the data, organized. | n/a |

Notes:

- The current `core/llm.py` hard-caps output at 700 tokens — the summarize path gets
  a **`max_tokens` parameter** (per level); the default for other callers is unchanged.
- Level + window + model + job/event counts are all stored on the archive row, so any
  past report is fully explainable (accountability).
- LLM calls on this path are not token-metered in v1 (same as the existing `/query`
  path) — flagged as a known gap, not a blocker.

---

## 6. Edge cases & guardrails

- `"Unsorted"` can never be a project (existing check, kept).
- No `DELETE /projects` in v1 — deleting metadata would orphan the folder; folders
  outlive their metadata. (Revisit if/when real sharing lands.)
- Member add requires the username to exist in `users` (`404` otherwise); the
  `POST /users` login-or-create path is how extra test users are minted.
- Goal edits by the same human are fine (history records it); the “human-only”
  guarantee is *endpoint exposure* — nothing in the MCP toolset touches goals/members.
- Summary scoping uses the **resolved folder** (same rule the canvas uses) so the
  report always matches what the user sees in the circle.
- Time windows computed server-side in UTC; `1q` = 90 days.
- Hydration: all new UI is client-rendered modals — no SSR divergence.

## 7. Test plan (headless CDP, real data, as before)

1. **Create** via UI (name + goal + selective filter) → DB row, owner member, job
   attached; `409` attach-mode path verified; `GET /projects` list includes the
   new 0-job project (meta only — no `goal_history`).
2. **Pips** — mint a second user (`POST /users`), add as member → 2 pips + shared
   trait on the circle; owner pin (`DELETE` owner → `403`).
3. **Goal** — edit via swarm-card → `goal_history` has both entries, badge shows new
   `set_by/at`; MCP toolset contains no goal/member endpoints (static check).
4. **Filter flag** — assign a `writing` job to an `allow=[code]` project → amber
   “outside filter” badge in swarm-card; assignment succeeds (soft).
5. **Swarm-card** — open button (no drag/select side-effects), `Esc`/backdrop close,
   job list, lens `1h` vs `1q` changes the visible set.
6. **Reports** — `short`/`medium`/`detailed` (LLM or `template` fallback) all
   persisted & listed; `ludicrous` structured dump contains the full event log;
   re-fetch an archived report by id.
7. **Persistence** — reload → pips, goal, filter, archive all intact.

## 8. Build order

| phase | scope | verify | status (2026-11-25) |
|---|---|---|---|
| **1** | Models + migration `0009` + seed | API up, seed correct, `folders` extended | ✅ `create_all` + idempotent seed live; `GET /folders` extended (§2.4) |
| **2** | API: CRUD, members, summarize + archive endpoints | curl pass incl. fallback path | ✅ 48/48 — `phase2_api_test.py` |
| **3** | `web/lib/api.ts` client | `tsc --noEmit` | ✅ 16/16 smoke — `phase3_client_smoke.ts`; + `req()` 204 No-Content fix |
| **4** | Circle: pips + shared trait + open button + create form | headless: create, 409, pips | ✅ 29/29 — `phase4_swarm_ui_test.cjs` |
| **5** | `SwarmCard`: goal, filter, lens, job list, mismatch flags | headless: open/close, flag, lens | ✅ 32/32 — `phase5_swarm_card_test.cjs` |
| **6** | Reports panel + archive | headless: 4 levels, archive re-fetch | ✅ 22/22 — `phase6_reports_test.cjs` |
| **7** | Docs (this file + swarm README section) + full regression (swarm tests) + deploy | 17/17 prior suite + new suite | ✅ docs updated; full regression 48/48 · 16/16 · 29/29 · 32/32 · 22/22 · tray 17/17; deployed to :3000 |

Each phase ends with a Dokkaebi work-log entry; screenshots attached on completion.

## 9. Delivery notes (2026-11-25)

- **Suites** — the headless CDP suites live in the session scratchpad
  (`phase4/5/6_*.cjs`, `swarm_tray_collapse_test.cjs`); server/client suites:
  `phase2_api_test.py` (48/48), `phase3_client_smoke.ts` (16/16). All clean up
  their own test data (jobs restored to canonical homes, test project rows
  deleted) — the demo state (4 circles, `Swarm Test Project` with goal history,
  6 archived reports, shared with `demo`) is left intact.
- **LLM path** — this environment has no LLM keys, so the UI runs show the
  deterministic `template` fallback (badged amber) and the `structured`
  ludicrous dump (badged cyan); the LLM levels themselves are verified at the
  API layer (`generate_text` + `max_tokens` per level, §5).
- **Migration** — `0009_project_swarm.py` is the alembic record; the live schema
  comes from `create_all` + `_seed_projects` at startup (§2.4). Do **not** run
  `alembic upgrade` in this workspace — the pre-existing `0008` tables would
  crash it.
- **Human-only guarantee** — re-verified at delivery: `core/tools.py` (the MCP
  toolset) exposes no project/goal/member/summary functions; agents can file
  work into a project folder, but goals, sharing, and reports are human-driven
  endpoints only.
