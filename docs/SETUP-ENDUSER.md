# Dokkaebi — End-User Setup Guide

> Who this is for: the **human who uses** Dokkaebi — you connect your AI assistant
> (LM Studio / Claude Desktop / any function-calling model) and then watch, review,
> and organize your agents' work in the dashboard.
>
> If you are the person **running the server**, read [SETUP-ADMIN.md](SETUP-ADMIN.md) first —
> you need the server running, your login, and (optionally) an agent credential before
> starting here.

---

## What Dokkaebi does for you

Your AI assistants report their work to one place — a live **board** of jobs with
status, digests, cost, and a full timeline per job. When an agent's context runs out
it hands off, and the *next* agent (any model) picks up from the handoff document.
You also organize work into **project bubbles** and **mutual swarms** (explained in
[§7](#7-project-bubbles--mutual-swarms)) and generate archived **reports** on demand.

You do none of the logging yourself. Two pieces make it automatic:

1. **The Dokkaebi skill** — a Markdown file (the "MD") your agent reads at the start
   of every session. It tells the agent *how and when* to report.
2. **The MCP connection** — the pipe that carries the reports to the server. Even
   without the skill, the server records every MCP connection and tool call on its
   own; the skill makes the reports *meaningful*.

---

## 1. What you need before you start

| Item | Where it comes from |
|---|---|
| A running Dokkaebi server (API on port **8100**, dashboard on port **3000**) | your admin ([SETUP-ADMIN.md](SETUP-ADMIN.md)) |
| Your dashboard URL, e.g. `http://localhost:3000` | your admin |
| Your **username + password** (first time: an **invite code** `DOK-…` from your admin) | your admin |
| A desktop app that runs AI agents — **LM Studio (Bionic)**, **Claude Desktop**, or any app with function-calling | you |
| (Recommended) an **agent credential** (`client id` + `dkb_sc_…` secret) | your admin, or you — see [SETUP-ADMIN.md §9](SETUP-ADMIN.md#9-connecting-an-agent--agent-credentials) |

---

## 2. Log in to the dashboard

Open the dashboard URL (e.g. `http://localhost:3000`):

- **First time** — you were given an invite code (`DOK-XXXXX-…`): choose **create
  account**, enter your **username + password + invite code**. One code = one
  workspace; the code is consumed when you register (or after 7 days).
- **Every time after** — sign in with **username + password**. Signing in again
  never kills an existing session — tokens coexist, so a fresh login just issues
  another valid token while the old one keeps working until it expires.
- The login screen also accepts a **raw token** (`dkb_…`) directly if your admin
  hands one to you (ops path).

Once in, the **board** (top right: **grid / board** toggle) is your main surface —
[§6](#6-using-the-dashboard) and [§7](#7-project-bubbles--mutual-swarms).

![Login screen — sign in, create account with an invite code, or paste a token](screenshots/login.png)

*The login screen — **Sign in** (username + password), or paste an existing
`dkb_…` token (ops path).*

![Create account — username, password, and your admin's invite code](screenshots/register.png)

**Create account** — first time only: username + password + your admin's one-time
invite code.

---

## 3. Install the Dokkaebi skill (the MD)

The skill ships as the ready bundle **`dokkaebi-skill.zip`** (repo root) — it
unzips to the folder below. (Its source lives in [`docs/skill/`](skill/) if you
want to read or edit the MD directly.) It contains:

```
dokkaebi/
├── SKILL.md     ← the instructions your agent follows (the "MD")
└── gen_id.py    ← tiny helper that creates/validates the session's unique ID
```

### LM Studio (Bionic) — recommended

1. Extract **`dokkaebi-skill.zip`** (repo root) and copy the `dokkaebi` folder
   into LM Studio's skills folder:

   ```
   %USERPROFILE%\.lmstudio\skills\dokkaebi\SKILL.md
   %USERPROFILE%\.lmstudio\skills\dokkaebi\gen_id.py
   ```

   (macOS/Linux: `~/.lmstudio/skills/dokkaebi/…`)
2. Start a **new session**. The skill is now listed as **dokkaebi**; the agent reads
   it at session start and follows the reporting workflow automatically — no prompt
   engineering needed.
3. That's it. The skill is plain Markdown + one Python helper, so any agent host
   that can read files and run Python can use it (see below).

### Claude Desktop

No skill file needed. Claude Desktop talks to the **MCP server directly** (next
section) — and the server sends an `instructions` block in its `initialize`
response that reminds the agent of the reporting contract.

### Any other agent host

The skill is just Markdown. If your host supports rules/skills files, install it the
same way as LM Studio. If not, you can point the agent at `SKILL.md` at the start of
a conversation ("follow this workflow: <paste path>") — the contract it describes
(same table as the MCP tools) works with **any model**, including local ones via
Ollama/vLLM.

### What the agent does with the skill (so you know what to expect)

At the start of every session, per the skill:

1. Resolve one **unique session ID** (`XXXXX#XXXXXXXXXX`) — generated by `gen_id.py`,
   reused across handoffs so the whole run stays trackable.
2. `agent_register` (once per agent identity) → `job_create` (task, tags, optional
   project).
3. **As it works**: `job_log` events (progress / decision / tool_call / artifact /
   error / note) + `job_status` (progress %, tokens, cost).
4. **Before its context runs out**: `job_handoff` — freezes a versioned
   `context.md` + diff so the next agent can resume.
5. `job_complete` / `job_fail` — closes the job; the final digest appears on your
   board.

> Independently of all of this, the server **records every MCP connection itself**
> (handshake, every tool call, session close) — so even a non-cooperative agent
> leaves a trace.

---

## 4. Connect your desktop app (pick one)

> All paths below assume the server is running on your machine
> (`http://localhost:8100`). For a remote server, swap the host in the
> `DOKKAEBI_*` values.

### Option A — LM Studio (MCP over stdio, via `dok.cmd`)

The repo ships a Windows launcher, **`dok.cmd`** (repo root). It starts the MCP
server (`python -m dokkaebi_mcp`) with the right `PYTHONPATH`/DB and loads an
optional `mcp-host.env` (agent credential) from the repo folder.

1. Put your identity in one of the two supported forms (ask your admin which one
   you got):
   - **Agent credential (recommended)** — create `mcp-host.env` next to `dok.cmd`
     (template: `mcp-host.env.example`):

     ```
     DOKKAEBI_CLIENT_ID=<your agent's client id>
     DOKKAEBI_CLIENT_SECRET=<dkb_sc_...>
     ```

     The launcher mints a short-lived token **in-process** and re-mints it
     automatically before expiry — no token to babysit.
   - **User token** — set `DOKKAEBI_TOKEN=dkb_…` in the launcher's environment.
2. Point LM Studio's MCP client config at the launcher:

   ```json
   {
     "mcpServers": {
       "dokkaebi": { "command": "D:/path/to/dokkaebi/dok.cmd" }
     }
   }
   ```
3. Chat. The agent (following the skill from §3) reports as it works.

### Option B — Claude Desktop

Use the shipped config [`examples/claude_desktop.json`](../examples/claude_desktop.json):
set `cwd` to the folder where the Python project + `.venv` live, and put your
identity in `env` — either `DOKKAEBI_TOKEN` (user token) or
`DOKKAEBI_CLIENT_ID` + `DOKKAEBI_CLIENT_SECRET` (agent credential). Merge it into
Claude's `claude_desktop_config.json` (or `claude_desktop_config.encrypted.json`
on newer builds).

### Option C — OpenAI / any function-calling model (no native MCP)

`GET /api/v1/tools` returns the exact tool schemas (single source of truth). The
pattern for wiring them into a function-calling loop is
[`examples/openai_function_calling.py`](../examples/openai_function_calling.py)
(`DOKKAEBI_BASE_URL` + `DOKKAEBI_TOKEN`).

### Option D — plain REST (scripts, CI, curl)

```bash
curl http://localhost:8100/api/v1/jobs \
     -H "Authorization: Bearer <token>"
# API docs (OpenAPI) at http://localhost:8100/docs
```

Every MCP tool has a 1:1 REST endpoint — see the table in the
[README](../README.md#the-agent-contract-mcp-tools).

---

## 5. What you get in the dashboard

- **Board (at a glance)** — three surfaces over the same live data: **grid**
  (default), **board** (classic cards), and **swarm** (bubbles, next section).
  Every job shows type badge, one-line outcome, status, progress, agent + model,
  cost, last activity, "via …" (which client/app it came from). Filters
  (status / agent / workflow / search) + full-text and **semantic** work-log
  search.
- **Job page** — the full timeline (decisions, tool calls, errors, artifacts),
  **in-house code review** (approve / request changes / reject + comments), the
  **handoff chain** with each `context.md` + diff, and resume instructions.
- **Reporting area** (`/reporting`) — per-project **AI-summary reports**: pick a
  timeframe, the agent does the summarizing (you never block on it), and entries
  arrive live in an append-only **report feed**. The full structured record is
  archived with every report — viewable and exportable (`.md` / `.json` / print).
- **MCP sessions strip** — which client connected, when, and what it produced.

![The at-a-glance board in grid view with project cards](screenshots/board.png)

*The board — grid view by default (top-right toggle: **grid / board**; swarm is
set in ⚙ admin → You → Board & display). Live-updating via WebSocket.*

![Job page — timeline, events, code review, handoff](screenshots/job.png)

*The job page — the full timeline (phases + events), deliverables & code review,
and the handoff chain.*

![Job page — code review with the proposed diff](screenshots/code-review.png)

**Code review** — the proposed change as a diff, approve / request changes /
reject.

![Reporting area — projects on the left, the report feed on the right](screenshots/reporting.png)

*The reporting area — pick a project and timeframe, start an AI-summary report;
entries arrive live in the append-only feed.*

---

## 6. Using the dashboard

1. **Log in** (§2).
2. **Ask your agent for work** in LM Studio / Claude Desktop. Within a minute the
   job appears on the board — live-updating as the agent logs.
3. **Click a card** → job page: read the timeline, review any proposed code,
   follow handoffs.
4. **Organize** — drag the job into a **project bubble** (or leave it in the
   Unsorted tray; file it later).
5. **Report** — open the bubble → **report** → pick level + window → generate.
   Every report is archived and exportable (.md / .json / print).

---

## 7. Project bubbles & mutual swarms

The **swarm view** (one of the three board surfaces — pick it in ⚙ admin → You →
**Board & display**) is the project-level picture: a canvas of **bubbles**, each
one a container of work. There are two kinds.

![Swarm view — project bubbles and a mutual-swarm bucket on the canvas](screenshots/swarm.png)

*The swarm canvas — project **bubbles** (circles), a **mutual-swarm** bucket
(rounded violet box with `⇌`), the Unsorted tray on the left, and the
Active / Delivered / Archived board switcher top-right.*

### 7.1 The two container types

| | **Project bubble** | **Mutual swarm** |
|---|---|---|
| Shape | **Circle** | **Rounded box, lighter violet, `⇌` badge** |
| Goal | **Required** — the human-set endstate ("what must be delivered?") | **None by design** — it's a bucket |
| Purpose | one goal-driven deliverable | **shared, reusable work** used by several projects |
| Members | yes — pips on the circle (owner + members) | n/a |
| Reports | yes — level × window, archived | n/a (its jobs are reviewed where used) |
| Merge into | projects only (project → project) | mutuals only (mutual → mutual) |

**Rule of thumb:** work that *delivers something* → project. Work that *serves
several projects* (shared fixes, platform chores, ongoing maintenance) → mutual.

### 7.2 Project bubbles — day to day

- **Create** — click the dashed **＋** circle (pinned to a screen corner; 📌 moves
  the corner), name it, set the **goal** (required), pick **acceptable work types**
  (optional — a *soft* filter: mismatching jobs are flagged amber `⚠ outside
  filter`, never blocked). You can also **drop a job card** onto ＋ to create
  *and* file the job in one step.
- **File work** — drag cards from the **Unsorted tray** (left) onto the bubble.
  The bubble's size grows with job count; live work makes it **glow** and stream
  animated edges between active bubbles.
- **Open** — **click the bubble**: the board clears (other circles ghost), all its
  jobs fan out as **review cards** with bezier connectors to the hub, and the
  **details** panel opens next to it. `Esc` / backdrop click restores the board.
- **Details (SwarmCard)** — goal + full change history (`human-approved` badge,
  set by / when), work-type filter, a **time lens** (`1h | 1d | 1w | 1q`), the job
  list (status, agent, cost), and the **reports** panel.
- **Reports** — pick a level (`detailed` or `ludicrous` — full structured record,
  no LLM) × a window (presets or **custom** date range) → **Generate**. Works
  offline (deterministic `template` engine when no LLM is reachable). Every report
  is **archived** (append-only, no delete) with an accountability header
  (level · range · model · jobs/events · by · when), and exportable as
  **`.md` / `.json` / print (→ PDF)**.
- **Deep link** — `http://localhost:3000/?project=<name>` opens that bubble
  directly (used by report headers, marked ↗).

![An opened project bubble — review cards fanned out around the hub with the details panel](screenshots/swarm-open.png)

*An opened bubble — every job fanned out as a **review card** connected to the
hub, with the **details panel** (goal, work types, time lens, jobs, reports)
next to it. `Esc` restores the board.*

### 7.3 Mutual swarms — the sharing model

A mutual-swarm is a **job bucket**: jobs placed in it live there, and project
bubbles can **use** them.

- **Share (the core flow)** — drag a bucket job onto a project bubble and you're
  asked:
  - **Share with “P”** — the job **stays in the bucket**; a link is created and the
    bubble "uses" it. One job can be shared with any number of bubbles.
  - **Move to “P”** — the job **leaves the bucket** and P becomes its home.
- **Move breaks links (with an accountability warning)** — moving a job that is
  already shared lists **every bubble that uses it** and highlights their link
  lines in the dialog. Confirming removes all links. This is the shared-work
  safety net.
- **Un-share** — drag a shared job back onto its bucket (link removed, job stays).
- **Link lines** — faint at rest; bright while the mutual (or a using project) is
  selected/open.
- **Merge** — drag one mutual onto another (or select → `merge` → drag): bucket
  jobs re-home, links are **preserved** (they point at the jobs, not the bucket).
  Undo: 60 s toast **and** a persistent `undo merge` row on the archive card.

### 7.4 Lifecycle — the three swarm boards

Top-right, beside the swarm/board toggle: **Active swarms | Delivered swarms |
Archived swarms**.

- **Mark delivered** (projects, **human-only** action) — the bubble moves to
  **Delivered swarms** as a locked, read-only state (reports + details only).
  Shared jobs are **copied in** at delivery (dashed `⇌` border) so the record is
  self-contained; originals stay in their buckets. `restore to active` reopens it.
- **Archive** — select → `archive`: the bubble leaves the active board (jobs stay
  filed where they are; goal/history/reports preserved), appears on **Archived
  swarms** (dimmed, with an `Unarchive` button and, if merged, its lineage
  `merged into “B” by … · [undo merge]`).
- **Delete** — archived bubbles can be hard-deleted from the archive board (red
  confirm: *"this cannot be undone"*); their job cards return to the Unsorted tray
  (the work is kept).

### 7.5 At-a-glance navigation

- **Zoom** `0.25×–3×` (wheel at cursor, or the bottom-right controls: `+ − fit 100% 1:1`),
  **pan** by dragging empty canvas. Bubbles can never be zoomed/panned out of the
  board.
- **Filters** (header chips): `All | Projects | Mutuals` · `All | Live | Idle` · name
  search. Excluded circles ghost to 5% — your arrangement is never reflowed.
- **Auto-arrange** — one click to a tidy organic layout when the board gets wild.

---

## 8. A day in the life (quick start)

1. Open the dashboard, log in.
2. In LM Studio: *"Add retry backoff to the gateway client, then fix the failing
   test."* — the agent registers, creates a job, and starts logging.
3. Watch the board: the job card appears, digests and progress update live.
4. Open the **swarm view**, click **＋**, create a project bubble with a goal
   ("gateway retry works + tests green"), drag the job in.
5. Mid-task the agent hits its context limit → **handoff** appears on the card.
   Tell a *different* agent: *"Resume job \<id\> — `context_get` it."* It picks up
   from `context.md` + the latest diff.
6. The agent proposes a code change → **approve it on the job page**.
7. Friday: open the bubble → **report** → `detailed` × `1w` → export `.md`.

---

## 9. Troubleshooting

| Symptom | What it means / fix |
|---|---|
| **401** | Wrong password, or a legacy account with no password (use your token), or an expired/revoked token — sign in again / ask admin to mint a fresh one. |
| **403 "password change required"** | Set a new password (login screen) before you'll get a token. |
| Agent isn't reporting | (1) skill folder in the skills dir? (2) MCP server configured (this guide §4)? (3) server up — ask admin. (4) new session? (skill is read at session start). |
| `dok.cmd` error: token not set | Put `DOKKAEBI_TOKEN` or the `mcp-host.env` credential pair next to it (§4 Option A). |
| Bubble won't open / board looks odd | Your canvas layout is saved in your browser's `localStorage` — reset it from the swarm view's controls or clear site data. |
| Can't create a project: goal missing | Goals are required for **projects** (mutuals have none by design). |

---

## More reading

- [SETUP-ADMIN.md](SETUP-ADMIN.md) — running the server, users, tokens, agent credentials
- [README.md](../README.md) — the agent contract (MCP tools)
