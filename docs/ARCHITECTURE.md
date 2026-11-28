# Dokkaebi — Architecture

## One diagram

```
 Claude ─┐  OpenAI ─┤  Ollama/vLLM ─┐
 (MCP)   │ (MCP or  │ (REST bridge) │
         ▼ function)▼               ▼
      ┌─────────────────────────────────────┐
      │  Dokkaebi Gateway (FastAPI)         │   stateless → scale out
      │  auth · REST · WebSocket            │
      └──────────────┬──────────────────────┘
                     ▼
      ┌─────────────────────────────────────┐
      │  Postgres (HA)                      │   users, agents, jobs,
      │  events · snapshots · summaries     │   events, context, code
      │  code_changes · worker_queue        │
      └──────────────┬──────────────────────┘
                     ▼
      ┌─────────────────────────────────────┐
      │  Worker (digest chain:              │   openai → anthropic → ollama
      │  openai→anthropic→ollama→template) │   → template (always works)
      └─────────────────────────────────────┘
                     ▲
      Dashboard (Next.js)  ← REST + WebSocket  (at-a-glance board + detail)
```

## Attribution model

`user → agents → jobs → events` — every action is traceable to **which user's
which agent** produced it. Agents are per-user; every query is scoped to the
authenticated user. Cross-user views (admin/ops) are a later addition.

## Source of truth

The **append-only event log** per job. Everything else is a view:
- dashboard timeline = ordered events
- handoff snapshots = context.md + diff + digest at a point in time
- at-a-glance board = precomputed summaries (template + LLM-upgraded)
- search = full-text + semantic (vectors as JSON on the event row; in-process
  cosine — portable across SQLite/Postgres; pgvector/HNSW is the scale step)
- NL assistant (`query_ask`) = ranked evidence + model-synthesized answer, offline fallback

## Scale posture (v1 = 10 users; headroom built in)

| Concern | v1 (test) | Scale step |
|---|---|---|
| Database | single Postgres (or SQLite local) | managed HA: standby + failover |
| Writes | append-only events, single node | monthly partitioning of `events` |
| Reads | replicas / precomputed digests | read replicas; digests already decouple board from hot path |
| Services | gateway + MCP + worker, one of each | run N stateless copies behind LB |
| Queue | `worker_queue` table | Redis Streams (same claim/mark API) |
| Blobs | inline diffs ≤ 256 KB | S3-compatible store for large artifacts |
| Search | full-text + semantic (JSON vectors, in-process cosine) + NL ask | pgvector HNSW; async embedding pipeline |

## Security posture (v1)

- Per-user tokens (`dkb_…`), hashed at rest (sha256), bearer on every call.
- MCP stdio clients get the token via environment (`DOKKAEBI_TOKEN`); streamable-HTTP MCP
  requires `Authorization: Bearer <token>` on every request (401 + WWW-Authenticate otherwise).
  Both accept the same per-user tokens; HTTP sessions are attributed to that user.
- Open signup is **on** for the test phase (`DOKKAEBI_ALLOW_OPEN_SIGNUP`);
  turn it off when adding real auth (sessions/OIDC).
- No secrets in the event log: payloads are agent-supplied; treat them as
  untrusted input at render time (dashboard sanitizes).

## Repo map

```
core/           domain logic + models + schemas (single source of truth)
server/         FastAPI gateway (REST + WebSocket)
dokkaebi_mcp/   FastMCP server (stdio + HTTP) — same service calls
worker/    digest + embedding worker (fallback chains; always works offline)
examples/  demo story, Claude config, OpenAI bridge
tests/     lifecycle + contract tests (SQLite, offline)
docs/      this file + context.md spec
```
