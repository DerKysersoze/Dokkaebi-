# Dokkaebi — End-User Flow Board

> A mermaid "board" of seven diagrams covering the **entire Dokkaebi flow from the
> end-user (human operator) perspective**, with the agent as the counterpart actor —
> every status state a job card can have is drawn out and annotated.
>
> **Generated:** 2026-11-26 · session `HUxjy#2jvxDfLIqa` · every state below is backed
> by code — see the *Evidence index* at the bottom.
>
> **How to read this board**
>
> | Symbol | Actor |
> |---|---|
> | 🧑 | **Human operator** — uses the dashboard (board, job page, swarm canvas, admin) |
> | 🤖 | **Agent** — any model (Claude · OpenAI · Ollama · LM Studio) reporting via MCP or REST |
> | ⚙️ | **Dokkaebi system** — gateway, store, worker, live WebSocket |
>
> *Open* states accept further work; *closed* states reject it with `409` (enforced
> server-side, not just in the UI).

---

## D1 · The end-to-end journey

The whole product in one picture: a human sets up access and watches/reviews/decides;
an agent connects and reports; the system records, digests, embeds, and streams it live.

```mermaid
flowchart LR
    subgraph HUMAN["🧑 Human operator (dashboard)"]
        direction TB
        H1["Login — username to token dkb_...<br/>test-phase login, POST /users"]
        H2["Live board — glance cards<br/>work-type badge · outcome line · phase shape<br/>fact chips · status dot · cost · digest · 'via ...' line"]
        H3["Job page — event timeline · digests<br/>handoff chain · review UI · MCP footer"]
        H4["Code review — approve · request changes<br/>reject · reopen · close (plus comment)"]
        H5["Swarm canvas — create project · attach jobs<br/>goal · work-type filter · members · expand"]
        H6["Reports — short · medium · detailed · ludicrous<br/>window 1h · 1d · 1w · 1q · custom range"]
        H7["Project lifecycle — deliver · archive<br/>merge plus undo · restore · delete"]
        H8["Admin — settings · MCP console<br/>SQL browser · worker stats"]
    end

    subgraph AGENT["🤖 Agent — any model (Claude · OpenAI · Ollama · LM Studio)"]
        direction TB
        G0["Connect — MCP stdio / streamable-HTTP<br/>or plain REST, bearer token dkb_..."]
        G1["agent_register<br/>name · provider · model · tags to agent_id"]
        G2["job_create — task · repo · branch<br/>work_type · project to job_id (status=active)"]
        G3["job_log as work proceeds<br/>progress · decision · tool_call · artifact<br/>error · note · message"]
        G4["job_status — active to paused<br/>progress percent · tokens · cost"]
        G5["code_propose — diff · title · base/head sha<br/>to CodeChange vN (ready)"]
        G6["code_status — polls<br/>ready · changes_requested · approved · rejected"]
        G7["job_handoff — context.md plus diff<br/>to snapshot vN (status=handoff)"]
        G8["job_complete / job_fail<br/>final diff · reason (terminal)"]
        G9["context_get — successor resumes<br/>latest snapshot plus diff plus chain"]
        G10["context_search · query_ask<br/>semantic search · NL question to cited answer"]
    end

    subgraph SYS["⚙️ Dokkaebi system (gateway plus store plus worker)"]
        direction TB
        S0["MCP session capture — automatic<br/>handshake · every call ok/err · close"]
        S1["Append-only event log — source of truth<br/>events · code changes · review comments"]
        S2["Handoff snapshots plus digests<br/>versioned context.md · diff · headline"]
        S3["Digest worker — openai to anthropic<br/>to ollama to template (last resort)"]
        S4["Embeddings — openai to ollama<br/>to local-hash (always works offline)"]
        S5["WebSocket live fan-out to the board"]
        S6["Swarm store — projects · members<br/>job_links · report archive (append-only)"]
    end

    H1 -->|"token configured in the agent host"| G0
    G0 --> S0
    G0 --> G1
    G1 --> G2
    G2 -->|"job row plus first events"| S1
    G3 --> S1
    G3 --> G4
    G4 --> G3
    G5 --> S1
    G6 -->|"reads review state"| S1
    G5 --> G6
    G6 -->|"changes_requested: iterate"| G3
    G6 -->|"approved: proceed"| G3
    G7 --> S2
    G7 --> S3
    G8 --> S1
    G8 --> S3
    S3 --> S2
    S2 -->|"resume surface"| G9
    G9 -->|"continue this job or open a fresh one"| G3
    S1 --> S5
    S5 -->|"cards update live"| H2
    S1 --> S4
    S1 --> G10
    S4 --> G10
    S1 --> H3
    H2 -->|"click a card"| H3
    H3 --> H4
    H4 -->|"action plus comment recorded"| S1
    H5 --> S6
    H6 --> S6
    H7 --> S6
    H8 --> S6
    S6 --> H5
```

*Evidence:* agent contract + auto-session capture in [README.md](../README.md);
tool semantics in [core/tools.py](../core/tools.py); session capture in
[core/mcp_sessions.py](../core/mcp_sessions.py); digest chain in [core/llm.py](../core/llm.py).

---

## D2 · Job card lifecycle — every status state (the core diagram)

A job card on the board can be in **exactly five** states. Open states
(`active`, `paused`, `handoff`) accept further events; closed states
(`completed`, `failed`) reject everything with `409` — enforced server-side.

```mermaid
stateDiagram-v2
    [*] --> active : agent: job_create (task · work_type · project)
    active --> paused : job_status(status=paused) — agent or human via REST
    paused --> active : job_status(status=active)
    active --> handoff : job_handoff — snapshot vN frozen, digest enqueued
    paused --> handoff : job_handoff
    handoff --> active : job_status(status=active) — successor resumes work
    handoff --> handoff : job_handoff again — snapshot vN+1
    active --> completed : job_complete — progress=100 · finished_at · final digest
    paused --> completed : job_complete
    handoff --> completed : job_complete
    active --> failed : job_fail(reason) — finished_at
    paused --> failed : job_fail(reason)
    handoff --> failed : job_fail(reason)
    completed --> [*]
    failed --> [*]

    note right of active
        OPEN — accepts: job_log · log_message ·
        code_propose · job_status · job_handoff ·
        complete/fail. Board card streams live.
    end note

    note right of paused
        OPEN — work held, same allowances as
        active. Only active and paused are settable
        via job_status; the other three states
        require their dedicated calls (400 otherwise).
    end note

    note left of handoff
        CHECKPOINT — not terminal. A versioned
        ContextSnapshot (context.md plus diff plus
        digest) is stored; a successor agent reads
        context_get and continues this job or opens
        a fresh one. The job still accepts events.
    end note

    note left of completed
        CLOSED (terminal) — 409 on job_log ·
        job_status · code_propose · imports into it.
        Card freezes with final digest and the
        Result phase stamped onto the fingerprint.
        Importers never re-open a closed job.
        Close event records the audit actor
        {manual, actor} — manual=True: human
        Close-job card (REST); False: agent MCP.
    end note

    note left of failed
        CLOSED (terminal) — same 409 wall as
        completed. The card headline shows the
        last error (FAILED: ...). Close event
        carries the same {manual, actor} audit
        data as completed.
    end note
```

*Evidence:* state set in [core/common.py:10](../core/common.py#L10)
(`JOB_STATUSES = ("active", "paused", "handoff", "completed", "failed")`) and
[core/schemas.py:12](../core/schemas.py#L12); transition rules and the 409 wall in
[core/jobs.py:120](../core/jobs.py#L120), [core/jobs.py:146](../core/jobs.py#L146),
[core/jobs.py:187](../core/jobs.py#L187), [core/jobs.py:200](../core/jobs.py#L200),
[core/jobs.py:217](../core/jobs.py#L217); closed-job guard on review in
[core/code_review.py:19](../core/code_review.py#L19); importer rule ("a user-closed
job is never re-opened by an importer") in [core/importers.py:137](../core/importers.py#L137)
and [core/importers.py:154](../core/importers.py#L154).

---

## D3 · Code-review loop — in-house, versioned (no GitHub)

Each `code_propose` creates a **new version row** (v1, v2, …) on the job — the
previous version stays with its status, so the review history is auditable.

```mermaid
stateDiagram-v2
    [*] --> ready : agent: code_propose(diff · title · base/head sha) to version vN
    ready --> approved : human: approve (plus optional comment)
    ready --> changes_requested : human: request_changes (plus comment)
    ready --> rejected : human: reject (plus comment)
    ready --> closed : human: close
    changes_requested --> ready : human: reopen — agent may iterate
    rejected --> ready : human: reopen
    approved --> [*]
    closed --> [*]

    note right of ready
        The agent polls code_status and acts on
        the state: ready means review is pending,
        changes_requested means iterate and
        propose vN+1, approved means proceed.
    end note

    note left of approved
        Terminal for this version. A later
        code_propose always opens a fresh
        version row (vN+1), never reuses this one.
    end note

    note right of changes_requested
        The review note lands on the job timeline
        as a 'note' event with the comment, so the
        agent's own log shows what the human asked.
    end note
```

*Evidence:* actions in [core/schemas.py:13](../core/schemas.py#L13)
(`approve · request_changes · reject · reopen · close`), action-to-state map in
[core/code_review.py:29](../core/code_review.py#L29); versioning (`version = max+1`)
in [core/code_review.py:21](../core/code_review.py#L21); note event on the timeline
in [core/code_review.py:44](../core/code_review.py#L44).

---

## D4 · Swarm — project and mutual lifecycle

Two container kinds share the canvas: **project** circles (goal required, can be
delivered) and **mutual** boxes (goal-free job buckets, shared via links).
The human-only board switcher has **three states**: `Active | Delivered | Archived`.

### D4a · Project (`kind=project`)

```mermaid
stateDiagram-v2
    [*] --> active : human: create — goal required · 409 name collision to attach mode
    active --> archived : human: archive (optional merge lineage)
    active --> delivered : human: mark delivered — projects only, bucket jobs copied in
    archived --> active : human: unarchive — merge lineage kept for audit
    delivered --> active : human: restore — reason required (min 5 chars), recorded
    archived --> [*] : human: hard delete (Archived board only — safety gate)

    note right of active
        Jobs live here via jobs.project = name
        (or resolved from repo, else Unsorted).
        Goal may be replaced, never cleared;
        every state is kept in goal_history.
    end note

    note right of delivered
        LOCKED record state: read-only surface
        (details plus reports), never a merge
        target, no job moves in. Shared bucket
        jobs are copied in so the record is
        self-contained; restore reverts this.
    end note

    note left of archived
        Dimmed on the Archive board with an
        'archived' badge; Unarchive button;
        merge lineage row when it got here via
        merge (merged into X by who · when ·
        undo merge). Delivering while archived
        is refused (409) and archiving while
        delivered is refused (409) — the two
        states never touch directly.
    end note

    note left of active
        Hard delete is offered ONLY on the
        Archived board: the circle disappears
        from every board and cannot be
        recovered — but the WORK is kept: job
        cards return to the Unsorted tray,
        shared links are removed, and this
        project's archived reports are the one
        explicit exception to append-only.
    end note
```

### D4b · Mutual bucket (`kind=mutual`)

```mermaid
stateDiagram-v2
    [*] --> active : human: create — no goal (bucket by design)
    active --> archived : human: archive (merge target must be another active mutual)
    archived --> active : human: unarchive
    active --> [*]
    archived --> [*] : human: hard delete (Archived board only)

    note right of active
        A mutual is a HOME for shared work:
        jobs placed in it live there. Bucket
        jobs can be SHARED to project bubbles
        via job_links (the job stays in the
        bucket, the bubble 'uses' it) or
        MOVED (which breaks every link, with a
        warning listing the affected bubbles).
        Delivering is refused (400) — a mutual
        stays active or archived.
    end note
```

### D4c · Merge and share — the cross-container flows

```mermaid
flowchart TB
    M0["Two ACTIVE same-kind circles (project to project, mutual to mutual)"]
    M0 --> M1{"Human drops A onto B (or merge mode)"}
    M1 -->|"valid target: same kind · active · not delivered"| M2["Confirm dialog — jobs of A re-assigned to B (per-job result shown)"]
    M2 --> M3["A archived with lineage: merged into B by who · when"]
    M3 --> M4["UNDO — 60 s toast, or persistent 'undo merge' row on A's archive card: jobs move back, A unarchived"]
    M1 -->|"invalid: different kind (400) · delivered (409) · archived (409) · self (400)"| M5["Refused — A stays where it was dropped"]
    L0["Bucket job (home = mutual) dragged onto a project bubble"]
    L0 --> L1{"Share-or-move prompt"}
    L1 -->|"Share with P"| L2["job_link created — job STAYS in the bucket, line drawn between circles"]
    L1 -->|"Move to P"| L3["Job re-homed to P — ALL existing links removed (warning dialog lists each using bubble, link lines highlighted)"]
```

*Evidence:* transitions and their 400/409 guards in [core/projects.py:394](../core/projects.py#L394)
(archive), [core/projects.py:427](../core/projects.py#L427) (unarchive),
[core/projects.py:443](../core/projects.py#L443) (deliver), [core/projects.py:501](../core/projects.py#L501)
(restore), [core/projects.py:536](../core/projects.py#L536) (delete),
[core/projects.py:562](../core/projects.py#L562) (link_job); board switcher + merge/undo
rules in [docs/swarm-v2.md](swarm-v2.md) (§R1b, §R3); goal rules in
[docs/project-swarm.md](project-folders.md) §1 and [core/projects.py:328](../core/projects.py#L328).

---

## D5 · Handoff and resume — "context is an artifact"

The signature Dokkaebi flow: one agent's context fills up, it freezes a versioned
snapshot, and any successor agent (any model) picks the work back up.

```mermaid
sequenceDiagram
    autonumber
    participant A1 as Agent A (outgoing)
    participant GW as Gateway (MCP plus REST)
    participant DB as Store (events · snapshots · summaries)
    participant WK as Digest worker
    participant H as Human (board plus job page)
    participant A2 as Agent B (successor)

    A1->>GW: job_handoff(context_md, diff, summary_note)
    GW->>DB: ContextSnapshot vN (context.md plus diff)
    GW->>DB: Summary scope=handoff (template headline)
    GW->>DB: job.status = handoff, event(handoff) appended
    GW-->>A1: snapshot id plus version
    GW->>WK: enqueue digest (job, scope=handoff)
    WK->>WK: chain: openai to anthropic to ollama to template
    WK->>DB: final digest headline stored
    Note over H,DB: the job stays OPEN (handoff) — card shows the handoff state
    H->>GW: opens job page — handoff chain, digests, timeline
    GW-->>H: latest snapshot plus chain plus events
    A2->>GW: context_get(job_id)
    GW-->>A2: snapshot vN plus chain (v1..vN) plus events plus code_status
    alt continue the same job
        A2->>GW: job_log / job_status / code_propose (handoff accepts these)
    else open a fresh job
        A2->>GW: job_create — references the old job in meta
    end
    A2->>GW: job_complete(final diff) or job_fail(reason)
    GW->>WK: enqueue final digest
    GW-->>A2: job closed (progress=100 or finished_at)
```

*Evidence:* handoff mechanics in [core/jobs.py:161](../core/jobs.py#L161)
(snapshot versioning, `job.status = "handoff"`, digest enqueue); resume surface in
[core/views.py](../core/views.py) `context_get`; the skill contract in
`~/.lmstudio/skills/dokkaebi/SKILL.md` (Step 4 handoff, Step 5 finish);
handoff/final digest scopes in [core/models.py](../core/models.py) `Summary.scope`.

---

## D6 · Plumbing — MCP sessions and the worker

### D6a · MCP session lifecycle (automatic, no agent cooperation needed)

```mermaid
stateDiagram-v2
    [*] --> open : initialize handshake (client · protocol · transport stdio or streamable-http)
    open --> closed : stdio process exit, or HTTP idle reaper (gap over DOKKAEBI_SESSION_SPLIT_GAP_SECONDS, default 600 s)
    closed --> open : host sends another call (observed activity is authoritative — re-opened)
    open --> hidden : human: hide in the MCP console (record kept, suppressed in the strip)
    hidden --> open : human: unhide
    closed --> [*]

    note right of open
        Every inbound message is appended to
        mcp_session_events (initialize ·
        tools/list · tools/call, success or
        error, duration_ms). Counters:
        tool_calls · errors. The first job
        created on the session is linked — the
        'via ...' line on each job card.
    end note

    note left of closed
        Long-lived hosts (LM Studio, some IDEs)
        are split into fresh logged sessions
        after the idle gap — one row per
        conversation, not one giant session.
    end note
```

### D6b · Worker queue and the digest/embed chains

```mermaid
flowchart TB
    E["events land on a job (coalesced per batch)"] --> Q["worker queue row"]
    H["job_handoff"] --> Q
    C["job_complete / job_fail"] --> Q
    Q --> P["pending"]
    P --> PR["processing — atomic claim (no double work)"]
    PR --> D{"digest engine — DOKKAEBI_DIGEST_CHAIN"}
    D -->|"provider reachable plus credentialed"| O1["openai model"]
    D -->|"provider reachable plus credentialed"| A1["anthropic model"]
    D -->|"local model running"| OL["ollama model"]
    O1 -->|"down or unconfigured"| A1
    A1 -->|"down or unconfigured"| OL
    OL -->|"down or unreachable"| T["template digest — deterministic, last resort, never a bare error"]
    T --> DONE["done — headline rendered on the board card"]
    O1 --> DONE
    A1 --> DONE
    OL --> DONE
    PR --> F["failed — recorded on the worker row"]
    E --> EMB["embeddings chain: openai to ollama to local-hash (always works offline)"]
    EMB --> DONE2["vectors stored on the event row (portable JSON)"]
    NOTE6["worker row states: pending | processing | done | failed"]
    PR -.-> NOTE6
```

*Evidence:* worker row states in [core/models.py:410](../core/models.py#L410);
digest + embedding fallback chains in [README.md](../README.md) (Configuration) and
[core/llm.py](../core/llm.py); session reaper/split rules in
[core/mcp_sessions.py](../core/mcp_sessions.py) and [README.md](../README.md)
("Automatic session logging").

---

## D7 · Dashboard surface map — what the human actually clicks

```mermaid
flowchart TB
    LOGIN["Login screen (test phase) — username to token dkb_... (a user may hold several tokens)"]
    LOGIN --> BOARD

    subgraph BOARD["Board page (live via WebSocket)"]
        direction TB
        GL["Glance cards — work-type badge · outcome line · phase fingerprint<br/>fact chips · status dot · cost · agent · digest · 'via ...' MCP line"]
        STRIP["MCP sessions strip — client · times · call counts · first job"]
        SWARM["Swarm canvas — project circles · mutual boxes (lighter violet, badge)<br/>chips · pips (shared) · live comet · streaming edges"]
        TRAY["Left rail — Unsorted tray (collapsible, persisted)"]
        BS["Board switcher — Active swarms | Delivered swarms | Archived swarms"]
        PLUS["new-project zone (viewport-anchored corner, pin control)"]
    end

    GL -->|"click card"| POP["JobPopup — detail plus move-to-project select"]
    POP --> JPAGE
    JPAGE["Job page — event timeline (all 9 event types) · digests (handoff · final · periodic)<br/>handoff chain · code-review UI · 'recorded via Dokkaebi MCP' footer"]
    JPAGE --> REV["Review panel — approve · request changes · reject · reopen · close (plus comment)"]
    REV --> POP
    SWARM -->|"click a bubble"| EXP["EXPAND state — every project job as a review card, bezier connectors to the hub<br/>cards stay draggable onto ghost circles to re-file"]
    EXP --> POP
    SWARM -->|"select a bubble — actions appear only while selected"| ACT["details · report · merge · mark delivered (projects) · archive"]
    ACT --> SCARD["SwarmCard (details) — goal plus history (human-approved badge) · work-type chips<br/>time lens 1h | 1d | 1w | 1q · job list with amber 'outside filter' badges · member pips"]
    SCARD --> REP["Reports — short · medium · detailed · ludicrous plus window or custom range<br/>Generate (spinner, ~30 s) · archive (append-only, no delete) · export .md / .json / print"]
    TRAY -->|"drag a card in"| SWARM
    BS --> SWARM
    PLUS -->|"click or drop a card"| SWARM
    BOARD --> ADMIN["Admin — settings (deployment plus user tiers) · MCP session console (hide)<br/>worker stats (pending | processing | done | failed)"]
    BOARD --> SEARCH["Search and query — semantic search (openai to ollama to local-hash)<br/>query_ask: natural-language question to grounded answer with cited sources"]
    JPAGE --> SEARCH
```

*Evidence:* board + card anatomy in [README.md](../README.md) ("Logging any kind of work")
and [docs/workflow-job-cards.md](workflow-job-cards.md); swarm canvas, expand, board
switcher in [docs/swarm-v2.md](swarm-v2.md); swarm card + reports in
[docs/project-swarm.md](project-swarm.md) §4–5; SQL browser in
[docs/sql-browser.md](sql-browser.md); admin area in
[docs/mockups/admin-area/README.md](mockups/admin-area/README.md); web routes in
[web/app](../web/app) (`page.tsx`, `job/`, `admin/`, `sql/`).

---

## Master reference — every status state on one table

| Entity | State | Meaning | Who moves it | Trigger / guard | Proof |
|---|---|---|---|---|---|
| **Job** | `active` | open — work in progress (default) | agent / human | `job_create` · `job_status(status=active)` | [core/common.py:10](../core/common.py#L10) |
| **Job** | `paused` | open — work held | agent / human | `job_status(status=paused)` | [core/jobs.py:146](../core/jobs.py#L146) |
| **Job** | `handoff` | open — versioned snapshot frozen, digest enqueued | agent | `job_handoff` | [core/jobs.py:187](../core/jobs.py#L187) |
| **Job** | `completed` | **closed** — 409 on further log/status/review/imports | agent / human | `job_complete` (MCP) · `POST /jobs/{id}/complete` (detail-view **Close job** card, orphaned/long-running) — progress=100, finished_at; close event records audit actor `{manual, actor}` (REST card = manual:true; MCP = manual:false) | [core/jobs.py:200](../core/jobs.py#L200), [server/routers/jobs.py:143](../server/routers/jobs.py#L143) |
| **Job** | `failed` | **closed** — 409 wall; card shows last error | agent / human | `job_fail(reason)` (MCP) · `POST /jobs/{id}/fail` (detail-view **Close job** card); close event records the same audit actor data | [core/jobs.py:217](../core/jobs.py#L217), [server/routers/jobs.py:151](../server/routers/jobs.py#L151) |
| **CodeChange** | `ready` | proposed, awaiting review | agent | `code_propose` (version vN) | [core/code_review.py:14](../core/code_review.py#L14) |
| **CodeChange** | `changes_requested` | human wants iteration | human | `request_changes` (+comment) | [core/code_review.py:29](../core/code_review.py#L29) |
| **CodeChange** | `approved` | human accepted | human | `approve` | [core/code_review.py:29](../core/code_review.py#L29) |
| **CodeChange** | `rejected` | human declined | human | `reject` | [core/code_review.py:29](../core/code_review.py#L29) |
| **CodeChange** | `closed` | review ended without verdict | human | `close` | [core/code_review.py:29](../core/code_review.py#L29) |
| **Project (project kind)** | `active` | on the Active swarms board | human | create (goal required) | [core/projects.py:246](../core/projects.py#L246) |
| **Project** | `archived` | on the Archive board; unarchive-able; delete-able | human | `archive` / `unarchive` | [core/projects.py:394](../core/projects.py#L394), [:427](../core/projects.py#L427) |
| **Project** | `delivered` | **locked** — read-only, no merge target, no job moves in; restore requires a reason (≥5 chars) | human | `deliver` / `restore` | [core/projects.py:443](../core/projects.py#L443), [:501](../core/projects.py#L501) |
| **Mutual (mutual kind)** | `active` / `archived` | bucket states; **never delivered** (400) | human | `archive` / `unarchive` | [core/projects.py:453](../core/projects.py#L453) |
| **MCP session** | `open` / `closed` / `hidden` | live / reaped-exit / console-suppressed (record kept) | system / human | handshake · reaper · `hide` | [core/models.py](../core/models.py) `MCPSession` |
| **Worker job** | `pending → processing → done / failed` | digest/embed queue lifecycle | worker | atomic claim | [core/models.py:410](../core/models.py#L410) |
| **Summary (digest)** | scope `handoff` / `final` / `periodic` | which moment the digest describes | system | handoff / close / interval | [core/models.py](../core/models.py) `Summary.scope` |
| **Report** | level `short · medium · detailed · ludicrous` × window `1h · 1d · 1w · 1q · custom` | report archive rows (append-only, no delete) | human | `summarize` | [core/projects.py:816](../core/projects.py#L816) |
| **Work type** (card badge) | `code · debug · research · writing · data · ops · review · support · planning · custom` | workflow taxonomy | agent (declared) or inferred | `job_create.work_type` | [core/workflows.py](../core/workflows.py) |
| **Event type** (timeline) | `system · progress · decision · tool_call · artifact · error · handoff · note · message` | the 9 kinds of logged event | agent / system | `job_log` / `job_message` / close | [core/schemas.py:11](../core/schemas.py#L11) |

---

## Evidence index

| File | Defines |
|---|---|
| [core/common.py:10](../core/common.py#L10) | `JOB_STATUSES` — the canonical five job states |
| [core/schemas.py:11](../core/schemas.py#L11) | event kinds + `JobStatus` + review actions |
| [core/jobs.py](../core/jobs.py) | job transitions, 409 wall on closed jobs, handoff/complete/fail mechanics |
| [core/code_review.py](../core/code_review.py) | review state map, versioning, timeline note |
| [core/projects.py](../core/projects.py) | project/mutual lifecycle guards (400/409), link rules, reports |
| [core/models.py](../core/models.py) | all tables: Job, Event, ContextSnapshot, Summary, CodeChange, MCPSession(+Events), Project(+Member/Summary/Link), WorkerJob, Setting |
| [core/importers.py](../core/importers.py) | import rules: closed jobs never re-opened; 409 on import into closed |
| [core/mcp_sessions.py](../core/mcp_sessions.py) | session capture, reaper, split gap, hide |
| [core/llm.py](../core/llm.py) | digest/embed model chains |
| [docs/project-swarm.md](project-swarm.md) | goals, members, reports (levels × windows), swarm card |
| [docs/swarm-v2.md](swarm-v2.md) | board switcher, expand, merge + undo, mutual buckets, links |
| [docs/workflow-job-cards.md](workflow-job-cards.md) | card anatomy (badge · outcome · fingerprint · chips) |
| [docs/sql-browser.md](sql-browser.md) | admin SQL surface |
| [README.md](../README.md) | product overview, agent contract, config, session logging |
| [web/app](../web/app) | the human's actual routes: board · job · admin · sql |
