# Dokkaebi — Agentic Work Observatory

**Design & Build Plan — v1 (2026-11-20)**

> One MCP server. Every model. Every agent's work, visible at a glance and in detail — including code work that can be handed off and resumed.

---

## 1. What we're building

A centralized **MCP (Model Context Protocol) server** that any agent — Claude, OpenAI, or open-source models (Ollama / vLLM / LM Studio) — connects to in order to report what it's working on. All work context flows into a **high-availability, scale-oriented database** and a **web dashboard** that renders it two ways:

- **At a glance** — a live board of agents and jobs: status, one-line digest, progress, risk flags, token/cost, last activity.
- **In detail** — a per-job timeline of decisions, progress, tool calls, errors, diffs, PRs, and the chain of handoffs between agents.

### Core principles

1. **One protocol, every model.** MCP is the primary surface; an identical REST API is the fallback for clients without MCP support. No model-specific forks.
2. **Append-only event log = source of truth.** Every job is a stream of immutable events. Queries, digests, search, and the timeline are all views over it. This is what makes the system auditable, replayable, and partitionable for scale.
3. **Digests are precomputed, not queried.** A worker generates short summaries at handoff/completion so the "at a glance" board is cheap and instant.
4. **Context is an artifact.** `context.md` is a versioned, human-readable handoff document — portable across models, repos, and teams.
5. **Stateless services, durable data.** API and MCP layers hold no state; Postgres (HA) holds truth; Redis queues smooth load. Scale-out and failover are design defaults, not retrofits.

---

## 2. Architecture

```
 ┌────────────────────────── Agents (any model) ──────────────────────────┐
 │  Claude (native MCP)   OpenAI (Agents SDK)   Ollama / vLLM / LM Studio │
 └──────────────┬───────────────────┬────────────────────────┬────────────┘
                │ MCP (stdio/HTTP)  │ function-calling       │ REST bridge
                ▼                   ▼                        ▼
        ┌───────────────────────────────────────────────────────────┐
        │            Dokkaebi Gateway (FastAPI)                     │
        │  auth (per-agent keys) · validation · rate limiting       │
        │  Ingestion: jobs / events / snapshots                     │
        │  Query:     list / detail / search / resume              │
        │  Live:      WebSocket event stream                       │
        └───────┬───────────────────────────────┬───────────────────┘
                │                               │
                ▼                               ▼
   ┌─────────────────────────┐      ┌──────────────────────────┐
   │ Postgres 16 (HA)        │      │ Redis (streams + cache)  │
   │ · agents / jobs         │      │ · work queues            │
   │ · events (partitioned)  │      │ · live fan-out           │
   │ · context snapshots     │      └──────────────────────────┘
   │ · summaries             │                     │
   │ · pgvector embeddings   │                     ▼
   └────────────┬────────────┘      ┌──────────────────────────┐
                │                   │ Summarization Worker     │
                │                   │ (any model, routable)    │
                │                   │ · digests · context.md   │
                │                   │ · embeddings · CI poll   │
                │                   └──────────────────────────┘
                ▼
   ┌──────────────────────────────────────────────────────────────┐
   │  Blob store (S3-compatible) — large diffs / context docs     │
   └──────────────────────────────────────────────────────────────┘
                ▲
                │ REST + WebSocket
   ┌──────────────────────────────────────────────────────────────┐
   │  Dashboard (Next.js)                                          │
   │  Overview board · Job timeline · Agent view · Code work ·    │
   │  Search (full-text + semantic) · Live updates                │
   └──────────────────────────────────────────────────────────────┘
```

### Component responsibilities

| Component | Stack | Responsibility |
|---|---|---|
| **MCP server** | Python, `mcp` SDK (FastMCP) | Tool surface for agents: job lifecycle, handoff, resume, code snapshots, search. Runs stdio (desktop clients) or HTTP streamable (servers). |
| **Gateway** | Python, FastAPI | REST API (identical semantics to MCP tools), WebSocket fan-out, auth, rate limits. Stateless → horizontal scale-out. |
| **Store** | PostgreSQL 16 + pgvector | Agents, jobs, **partitioned append-only events**, context snapshots, summaries, embeddings. HA via managed replication / Multi-AZ. |
| **Queue** | Redis Streams | Decouples ingestion from summarization, embedding, and CI polling; provides backpressure. |
| **Worker** | Python | Generates digests & `context.md` drafts, computes embeddings, polls CI/PR status. Model-routable (Anthropic / OpenAI / local). |
| **Blob store** | S3 / MinIO | Diffs and context docs above a size threshold; Postgres stores pointers + previews. |
| **Dashboard** | Next.js + Tailwind + shadcn/ui | The two-mode view: glance board + deep detail. |

---

## 3. MCP tool surface

Minimal, composable, model-agnostic. Every tool is also available as a REST endpoint (1:1 mapping).

| Tool | Purpose |
|---|---|
| `agent.register` | Register an agent identity (name, provider, model, tags). Returns `agent_id` + API key. Idempotent by name+model. |
| `job.create` | Start a job: task description, optional repo/branch, tags. → `job_id` |
| `job.log` | Append a structured event: `type ∈ {progress, decision, tool_call, artifact, error, handoff, note}` + text + optional JSON data. |
| `job.status` | Update status, progress %, ETA, token/cost counters. |
| `job.handoff` | **Context-limit checkpoint.** Freeze state: latest `context.md`, diff snapshot, recent events, summary. Produces a versioned handoff record. |
| `job.complete` / `job.fail` | Close the job with final summary + final diff. Triggers digest worker. |
| `job.list` | Query jobs by agent / status / repo / time / tags. |
| `context.get` | **Resume surface.** Returns latest `context.md`, latest diff, last N events, PR link, handoff chain. |
| `context.search` | Search across events & contexts: full-text, structured filters, and semantic (embeddings). |
| `code.snapshot` | Capture current git diff (unified patch) against a base ref; store as snapshot linked to job. |
| `pr.link` | Attach PR / commit / CI status to a job (pollable). |
| `query.ask` *(Phase 6)* | Natural-language question → worker translates to queries over the store → synthesized answer with citations to events. |

**Design notes**

- All tools take `job_id` (or agent-scoped defaults) — no global state leaks between agents.
- Events are cheap and small; heavy payloads (diffs, files) go to the blob store with a pointer in the event.
- `job.handoff` is the *required* call when an agent senses its context window is filling — the contract is: **log as you go, handoff before you die.**

---

## 4. Data model (PostgreSQL)

```sql
agents (
  id uuid PK, name, kind, provider, model,
  api_key_hash, tags text[], meta jsonb, created_at
)

jobs (
  id uuid PK, agent_id FK, task,
  status enum('active','paused','handoff','completed','failed','archived'),
  progress int, tokens_in bigint, tokens_out bigint, cost_usd numeric,
  repo, branch, base_sha, pr_url,
  tags text[], meta jsonb,
  created_at, updated_at, finished_at
)

events (                              -- source of truth, APPEND-ONLY
  id bigintgen PK, job_id FK, seq int,   -- per-job sequence
  type text, text text, data jsonb,
  embedding vector(1536), created_at
) PARTITION BY RANGE (created_at);     -- monthly partitions → scale + cheap retention

context_snapshots (
  id uuid PK, job_id FK, version int,
  context_md text,                 -- the handoff document
  diff_ref text,                   -- blob pointer (or inline if small)
  summary jsonb,                   -- worker-generated digest
  created_by text, created_at,
  UNIQUE (job_id, version)
)

summaries (
  id uuid PK, job_id FK,
  scope enum('handoff','final','periodic'),
  headline text,                  -- one-liner for the board
  details jsonb,                  -- {done, in_progress, next, risks, open_questions}
  model text, created_at
)
```

**Indexes & search layers**

- `events (job_id, seq)` for timeline; GIN on `data jsonb` for filtered queries.
- `tsvector` full-text index over `events.text` (fast, zero model cost).
- `pgvector` HNSW index on `events.embedding` (semantic search over event + context text).
- Query stack: **structured filters → full-text → semantic → NL assistant** (each layer optional; dashboard uses 1–3, `query.ask` uses 4).

---

## 5. Key flows

### 5.1 Job lifecycle

```
agent.register → job.create → job.log* (progress, decisions, tools)
              → job.status (progress %, tokens)
              → job.complete | job.handoff → job.fail
```

### 5.2 Context handoff (the "context limit" case)

1. Agent senses context pressure (or a long-running task needs a break).
2. `code.snapshot` → diff frozen to blob store.
3. `job.handoff` with `context_md` (agent-authored, or worker-drafted from events — agent may override).
4. Worker: finalizes digest, computes embeddings, links handoff record.
5. Job status → `handoff`. A new agent (same or different model) can now pick it up.

### 5.3 Resume

1. `context.get(job_id)` → worker returns: latest `context.md`, latest diff, last 50 events, PR link, handoff chain.
2. Agent writes `context.md` into the repo (convention: `CONTEXT.md` or `.dokkaebi/CONTEXT.md`) and applies/verifies the diff.
3. Continues; new events append to the same job stream; handoff chain grows.

**Handoff chain visualization** on the dashboard: `Agent A (Claude) → handoff v1 → Agent B (GPT) → handoff v2 → Agent C (local)` with the state at each transition.

### 5.4 Code work tracking

- `code.snapshot` stores a unified diff per checkpoint → rendered with syntax highlighting + file tree in the job view.
- `pr.link` + worker CI polling → live PR/CI badges on the board.
- Diffs above ~256 KB go to blob storage; Postgres keeps first N KB as preview.

### 5.5 At-a-glance digest

Worker produces, at handoff/complete:
- **headline** — one sentence ("Refactored auth middleware; 2 failing tests remain").
- **details** — `{done[], in_progress[], next[], risks[], open_questions[]}`.
- Board cards render headline + progress + status color + risk badge. Zero heavy queries on read.

---

## 6. HA & scale design (foundational, not bolted on)

| Concern | Design |
|---|---|
| **Database HA** | Managed Postgres with synchronous standby + automated failover (RDS Multi-AZ / Cloud SQL / Neon). Local dev: docker-compose Postgres. |
| **Write scale** | Append-only `events` partitioned by month → no hot rows, cheap vacuum, retention = drop partition. |
| **Read scale** | Dashboard reads hit replicas / cached digests; timeline queries are index-ordered (`job_id, seq`). |
| **Service scale** | Gateway + MCP are stateless → run N copies behind a load balancer. Worker is a consumer group on Redis Streams → scale by adding consumers. |
| **Backpressure** | Redis Streams between ingestion and enrichment (summaries, embeddings, CI poll). Ingestion never blocks on LLM calls. |
| **Storage scale** | Blobs in S3-compatible store; Postgres holds pointers + previews. |
| **Blast radius** | Per-agent API keys scoped to their own jobs (cross-agent reads configurable); dashboard auth separate. |
| **Observability** | Structured logs (OTel-ready), `/healthz`, `/metrics` (Prometheus), event-ingestion lag gauge on the queue. |

---

## 7. Multi-model integration

| Model family | Integration path |
|---|---|
| **Claude** | Native MCP: stdio server for Claude Desktop / Claude Code; HTTP streamable for API-based agents. |
| **OpenAI** | Agents SDK MCP client, or function-calling shim over REST (same tool schemas auto-generated). |
| **Open-source** (Ollama, vLLM, LM Studio) | REST bridge — same endpoints; optionally an MCP client wrapper (the `mcp` Python SDK client works with any MCP server). |
| **Summarization worker** | Provider-routed: `anthropic | openai | local`, configurable model per provider, automatic fallback chain. |

Tool schemas (JSON Schema) are generated once from the shared tool definitions → every surface stays in sync.

---

## 8. Dashboard design

### Overview board ("at a glance")
- Top strip: live counts — active agents, active jobs, completed today, failures, tokens burned.
- Job cards (group by agent / repo / status, toggleable):
  - Agent name + model badge (🟣 Claude / 🔵 OpenAI / ⚪ local)
  - Task (truncated), status pill (green / amber / red / blue-handoff)
  - Progress bar, elapsed, last activity
  - **One-line digest** (precomputed headline)
  - Risk flags, PR + CI badges, handoff count
- Live via WebSocket; cards animate on new events.
- **Readability goal: a new user gets the state of 10 jobs in under 10 seconds.**

### Job detail ("in detail")
- Vertical timeline: icon-coded events (decision ◆, progress ▸, tool ⚙, error ✕, handoff ⇄), each expandable to full text + JSON data.
- Diff viewer: file tree → syntax-highlighted unified diff per checkpoint.
- `context.md` rendered as Markdown, with version selector (handoff chain).
- PR/CI panel; token/cost chart over time.

### Agent view
- Per-agent history: success rate, avg job duration, common task types, handoff participation (gave / received).

### Search
- One box, three engines: full-text + filters + semantic ("what did the refactor agent decide about the cache layer?").
- Results deep-link into event positions in the timeline.

### Stack
Next.js 15 (App Router) + Tailwind + shadcn/ui + TanStack Query; `diff` rendering via `react-diff-view` / `prism`; Markdown via `react-markdown`; WebSocket client for live mode.

---

## 9. Build plan

Monorepo layout:

```
dokkaebi/
├── PLAN.md  README.md  docker-compose.yml
├── server/        # FastAPI gateway (ingestion, query, WS, auth)
├── dokkaebi_mcp/  # FastMCP server (stdio + HTTP) over shared tools
                   # (named to avoid shadowing the PyPI `mcp` SDK)
├── core/          # shared: tool schemas, models, DB, client lib (Python)
├── worker/        # summarizer, embedder, CI poller (Redis Streams consumer)
├── web/           # Next.js dashboard
├── examples/      # claude.json, openai_agents.py, ollama_bridge.py, demo_agents.py
└── docs/          # architecture, api, context.md spec, operations runbook
```

### Phase 1 — Foundation *(scaffold + store + ingestion)*
- Monorepo, docker-compose (Postgres 16 + pgvector, Redis, MinIO), CI lint/test.
- `core/`: SQLAlchemy models, Alembic migrations, API-key auth middleware.
- `server/`: agent register, job lifecycle, event ingestion (batched), job list/detail.
- **AC:** a shell script registers an agent, creates a job, logs 20 events, completes it — all via REST; data survives Postgres restart; events table is partitioned.

### Phase 2 — MCP layer *(the protocol surface)*
- `mcp/`: FastMCP server exposing the full tool table; stdio + HTTP streamable transports; same handler functions as REST (single source of truth).
- `examples/`: Claude Desktop config, OpenAI Agents SDK snippet, Ollama REST bridge, `demo_agents.py` (two fake agents running a scripted job end-to-end).
- **AC:** Claude Desktop completes a job via MCP tools; a non-MCP Python client does the identical job via REST; schemas are byte-identical.

### Phase 3 — Context & handoff *(the resume story)*
- `context.md` spec + template; worker drafts from events; `job.handoff` / `context.get` implemented; handoff chain stored.
- Worker: digest generation with provider routing + fallback; embeddings into pgvector.
- **AC:** demo agent A hits a simulated context limit → handoff → demo agent B (different provider) resumes from `context.md` + diff and completes the job; board shows the handoff chain.

### Phase 4 — Code work *(diffs & PRs)*
- `code.snapshot` (git diff capture, size-based blob offload, previews), `pr.link`, CI poller (GitHub), diff/PR rendering on the dashboard.
- **AC:** a job against a real repo shows checkpoint diffs with file tree, PR badge updates as CI runs, and the diff is replayable (applies cleanly to the base SHA).

### Phase 5 — Dashboard *(glance + detail)*
- Overview board, live WebSocket, job timeline, diff viewer, agent view, Markdown contexts.
- **AC:** with 3 demo agents and 8 jobs (mixed statuses, handoffs, PRs), a first-time user can state what each agent is doing and which jobs are at risk within 10 seconds.

### Phase 6 — Smart search + polish *(intuitive querying)*
- Full-text + semantic search UI; `query.ask` NL assistant (LLM → structured queries → cited answer); retention policies; load test (10k events/job stream); README, architecture doc, ops runbook.
- **AC:** "what did the refactor agent decide about caching?" returns the right decisions with links to timeline positions; ingestion sustains 500 events/s with p99 < 50 ms on the write path.

**Suggested order justification:** every phase ends with a demoable increment, and Phase 3 (handoff) is the differentiator — it's built before UI so the data model is proven by the resume contract first.

---

## 10. Open questions (defaults chosen — say the word to change)

1. **Stack** — Python (FastAPI + FastMCP) backend, Next.js dashboard, Postgres + Redis. *Alternative: all-TypeScript backend; or a different HA database (CockroachDB) if you want multi-region later.*
2. **Hosting** — local docker-compose first; deployment target? (self-hosted VM, AWS, GCP?)
3. **Dashboard auth** — single user for v1, or multi-user with roles?
4. **GitHub integration** — required for CI/PR polling in Phase 4, or just PR-URL display?
5. **Summarization models** — which provider keys are available (Anthropic / OpenAI / local Ollama)? Fallback chain order?
6. **Scale target** — "scale in mind" baseline: tens of agents / ~1k jobs/day, or hundreds of agents? (Affects whether we add blob offload and read replicas in v1.)
