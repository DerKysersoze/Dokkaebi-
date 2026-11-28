/* ============================================================
   Dokkaebi · job-card mockups (phase 4 of docs/workflow-job-cards.md)
   Real board data — exported from GET /api/v1/jobs for workspace "bionic".
   Regenerate: python examples/export_card_mockup_data.py
   ============================================================ */
window.DK_EXPORTED_AT = "2026-11-22T00:47:34.056286";
window.DK_WORKSPACE = "bionic";
window.DK_JOBS = [
 {
  "id": "8810344f-62ab-4b27-9866-6d848444e9e4",
  "task": "Build the nightly usage rollup from raw event logs into usage_daily",
  "status": "active",
  "progress": 55,
  "repo": "",
  "branch": "",
  "user": "bionic",
  "agent": {
   "name": "quarry",
   "provider": "lmstudio",
   "model": "qwen3-8b"
  },
  "headline": null,
  "code_change": null,
  "tokens_in": 7100,
  "tokens_out": 2900,
  "cost_usd": 0.06,
  "created_at": "2026-11-22T00:47:33",
  "updated_at": "2026-11-22T00:47:34.056286",
  "finished_at": null,
  "work_type": "data",
  "fingerprint": [
   {
    "kind": "intake",
    "n": 2
   },
   {
    "kind": "work",
    "n": 1
   },
   {
    "kind": "blocker",
    "n": 1
   },
   {
    "kind": "work",
    "n": 1
   }
  ],
  "facts": [
   {
    "key": "dataset",
    "value": "events"
   },
   {
    "key": "rows",
    "value": "184203"
   },
   {
    "key": "metrics",
    "value": "buckets=96"
   }
  ],
  "outcome": "events · 184203 rows · buckets=96 metrics",
  "progress_label": null,
  "handoff_count": 0
 },
 {
  "id": "b82a8dd2-8103-4cc3-a2f3-d6a257880b7e",
  "task": "Write the operator runbook for Postgres failover",
  "status": "completed",
  "progress": 100,
  "repo": "",
  "branch": "",
  "user": "bionic",
  "agent": {
   "name": "scribe",
   "provider": "openai",
   "model": "gpt-4o"
  },
  "headline": "Runbook complete: 2 drafts, 1,240 words, 9 sections incl. rollback + drill script.",
  "code_change": null,
  "tokens_in": 6800,
  "tokens_out": 5400,
  "cost_usd": 0.11,
  "created_at": "2026-11-21T04:44:55",
  "updated_at": "2026-11-21T04:44:55",
  "finished_at": "2026-11-21T04:44:55.891561",
  "work_type": "writing",
  "fingerprint": [
   {
    "kind": "intake",
    "n": 1
   },
   {
    "kind": "work",
    "n": 1
   },
   {
    "kind": "note",
    "n": 1
   },
   {
    "kind": "work",
    "n": 1
   },
   {
    "kind": "result",
    "n": 2
   }
  ],
  "facts": [
   {
    "key": "words",
    "value": "1240"
   },
   {
    "key": "draft",
    "value": "2"
   },
   {
    "key": "sections",
    "value": "9"
   }
  ],
  "outcome": "Draft 2 · 1240 words · 9 sections",
  "progress_label": "draft 2",
  "handoff_count": 0
 },
 {
  "id": "d6ec534f-4b51-410c-aafe-67f9b74d343c",
  "task": "Evaluate queue backpressure options for the digest pipeline",
  "status": "completed",
  "progress": 100,
  "repo": "",
  "branch": "",
  "user": "bionic",
  "agent": {
   "name": "scout",
   "provider": "anthropic",
   "model": "claude-sonnet-4"
  },
  "headline": "Recommendation written up: consumer groups + max-len, per-tenant cap deferred.",
  "code_change": null,
  "tokens_in": 9200,
  "tokens_out": 4100,
  "cost_usd": 0.14,
  "created_at": "2026-11-21T04:44:55",
  "updated_at": "2026-11-21T04:44:55",
  "finished_at": "2026-11-21T04:44:55.768769",
  "work_type": "research",
  "fingerprint": [
   {
    "kind": "intake",
    "n": 2
   },
   {
    "kind": "work",
    "n": 2
   },
   {
    "kind": "decision",
    "n": 1
   },
   {
    "kind": "result",
    "n": 2
   }
  ],
  "facts": [
   {
    "key": "question",
    "value": "backpressure strategy for digest pipeline"
   },
   {
    "key": "sources",
    "value": "7"
   },
   {
    "key": "findings",
    "value": "3"
   },
   {
    "key": "confidence",
    "value": "high"
   }
  ],
  "outcome": "7 sources · 3 findings · confidence: high",
  "progress_label": "7 sources",
  "handoff_count": 0
 },
 {
  "id": "414680d2-492c-462d-a337-618a9df42bc2",
  "task": "Fix the flaky worker heartbeat in the gateway",
  "status": "completed",
  "progress": 100,
  "repo": "",
  "branch": "",
  "user": "bionic",
  "agent": {
   "name": "tracer",
   "provider": "ollama",
   "model": "qwen3:8b"
  },
  "headline": "Heartbeat stable under load; claim query now bounded by a 5s timeout.",
  "code_change": null,
  "tokens_in": 18400,
  "tokens_out": 6200,
  "cost_usd": 0.09,
  "created_at": "2026-11-21T04:44:55",
  "updated_at": "2026-11-21T04:44:55",
  "finished_at": "2026-11-21T04:44:55.605947",
  "work_type": "debug",
  "fingerprint": [
   {
    "kind": "intake",
    "n": 2
   },
   {
    "kind": "work",
    "n": 1
   },
   {
    "kind": "blocker",
    "n": 1
   },
   {
    "kind": "work",
    "n": 1
   },
   {
    "kind": "decision",
    "n": 1
   },
   {
    "kind": "work",
    "n": 1
   },
   {
    "kind": "result",
    "n": 2
   }
  ],
  "facts": [
   {
    "key": "symptom",
    "value": "worker heartbeat drops under load"
   },
   {
    "key": "root_cause",
    "value": "queue poll holds row lock past heartbeat window"
   },
   {
    "key": "why_failed",
    "value": "claim-loop deadlock theory"
   },
   {
    "key": "blocked_paths",
    "value": "2"
   }
  ],
  "outcome": "Root cause: queue poll holds row lock past heartbeat window · failed path: claim-loop deadlock theory",
  "progress_label": null,
  "handoff_count": 0
 },
 {
  "id": "5631156d-f135-4695-a5ba-9a1ab0150d8b",
  "task": "Automatic MCP session logging: record every client connection (handshake, tool calls, close) server-side so sessions show on the board without agent cooperation; ship instructions to clients; fix new-user login bug found in tests",
  "status": "completed",
  "progress": 100,
  "repo": "Proj-dokkaebi",
  "branch": "",
  "user": "bionic",
  "agent": {
   "name": "bionic",
   "provider": "lmstudio",
   "model": "bionic-agent"
  },
  "headline": "Surfaces: GET /api/v1/sessions; worker reaper for idle HTTP sessions; board shows an 'MCP sessions' strip (client, transport, times, call/er",
  "code_change": null,
  "tokens_in": 0,
  "tokens_out": 0,
  "cost_usd": 0.0,
  "created_at": "2026-11-21T03:45:31",
  "updated_at": "2026-11-21T04:31:56",
  "finished_at": "2026-11-21T03:45:51.994767",
  "work_type": "code",
  "fingerprint": [
   {
    "kind": "intake",
    "n": 2
   },
   {
    "kind": "work",
    "n": 2
   },
   {
    "kind": "blocker",
    "n": 2
   },
   {
    "kind": "work",
    "n": 1
   },
   {
    "kind": "result",
    "n": 1
   }
  ],
  "facts": [
   {
    "key": "files",
    "value": "3"
   }
  ],
  "outcome": "3 files",
  "progress_label": null,
  "handoff_count": 0
 },
 {
  "id": "af120390-58e1-49fc-b8f9-b5ddf476103f",
  "task": "Redesign job detail page for readability (Proposal C 'Phase Inspector' + B's ∗all stream option) and fix job-card click that stuck on loading during client-side navigation",
  "status": "completed",
  "progress": 100,
  "repo": "Proj-dokkaebi",
  "branch": "",
  "user": "bionic",
  "agent": {
   "name": "bionic",
   "provider": "lmstudio",
   "model": "bionic-agent"
  },
  "headline": "Applied the useParams fix, tsc clean, next build clean, restarted the production server (PID 15960 → 2720), /job/… returns 200, MCP + API on",
  "code_change": null,
  "tokens_in": 0,
  "tokens_out": 0,
  "cost_usd": 0.0,
  "created_at": "2026-11-21T03:02:43",
  "updated_at": "2026-11-21T04:31:56",
  "finished_at": "2026-11-21T03:02:59.467626",
  "work_type": "debug",
  "fingerprint": [
   {
    "kind": "intake",
    "n": 2
   },
   {
    "kind": "decision",
    "n": 1
   },
   {
    "kind": "work",
    "n": 2
   },
   {
    "kind": "blocker",
    "n": 1
   },
   {
    "kind": "decision",
    "n": 1
   },
   {
    "kind": "work",
    "n": 1
   },
   {
    "kind": "result",
    "n": 1
   }
  ],
  "facts": [
   {
    "key": "symptom",
    "value": "stuck on loading until hard refresh"
   },
   {
    "key": "root_cause",
    "value": "id extracted from window.location.pathname instead of Next params"
   }
  ],
  "outcome": "Root cause: id extracted from window.location.pathname instead of Next params",
  "progress_label": null,
  "handoff_count": 0
 },
 {
  "id": "43b6e0dd-a2fe-4a21-a49c-a95a04cc3e82",
  "task": "Convert the ASCII logo (ascii_lgo.txt) into a scalable PNG and use it in place of the dashboard title text 'DOKKAEBI agentic work observatory'.",
  "status": "completed",
  "progress": 100,
  "repo": "dokkaebi",
  "branch": "",
  "user": "bionic",
  "agent": {
   "name": "bionic",
   "provider": "lmstudio",
   "model": "bionic-agent"
  },
  "headline": "Final diff attached",
  "code_change": null,
  "tokens_in": 0,
  "tokens_out": 0,
  "cost_usd": 0.0,
  "created_at": "2026-11-21T02:03:11",
  "updated_at": "2026-11-21T04:31:56",
  "finished_at": "2026-11-21T02:03:11.563515",
  "work_type": "custom",
  "fingerprint": [
   {
    "kind": "intake",
    "n": 1
   },
   {
    "kind": "work",
    "n": 1
   },
   {
    "kind": "decision",
    "n": 1
   },
   {
    "kind": "artifacts",
    "n": 1
   },
   {
    "kind": "work",
    "n": 1
   },
   {
    "kind": "blocker",
    "n": 1
   },
   {
    "kind": "decision",
    "n": 1
   },
   {
    "kind": "artifacts",
    "n": 1
   },
   {
    "kind": "note",
    "n": 1
   },
   {
    "kind": "artifacts",
    "n": 1
   },
   {
    "kind": "result",
    "n": 1
   }
  ],
  "facts": [],
  "outcome": null,
  "progress_label": null,
  "handoff_count": 0
 },
 {
  "id": "3549f436-a048-4dab-a0e4-b62f09c02a42",
  "task": "Fix LM Studio MCP client connection failure for the Dokkaebi MCP server (stdio), verify end-to-end, then wipe test data and re-establish clean credentials",
  "status": "completed",
  "progress": 100,
  "repo": "Proj-dokkaebi",
  "branch": "",
  "user": "bionic",
  "agent": {
   "name": "bionic",
   "provider": "lmstudio",
   "model": "bionic-agent"
  },
  "headline": "Final diff attached",
  "code_change": null,
  "tokens_in": 0,
  "tokens_out": 0,
  "cost_usd": 0.0,
  "created_at": "2026-11-21T01:24:31",
  "updated_at": "2026-11-21T04:31:56",
  "finished_at": "2026-11-21T01:24:49.086962",
  "work_type": "debug",
  "fingerprint": [
   {
    "kind": "intake",
    "n": 2
   },
   {
    "kind": "work",
    "n": 1
   },
   {
    "kind": "blocker",
    "n": 1
   },
   {
    "kind": "decision",
    "n": 1
   },
   {
    "kind": "work",
    "n": 1
   },
   {
    "kind": "note",
    "n": 1
   },
   {
    "kind": "artifacts",
    "n": 1
   },
   {
    "kind": "result",
    "n": 1
   }
  ],
  "facts": [
   {
    "key": "symptom",
    "value": "can't open file"
   },
   {
    "key": "root_cause",
    "value": "missing 'dok' command on PATH"
   },
   {
    "key": "blocked_paths",
    "value": "2"
   },
   {
    "key": "smoke_call",
    "value": "job_list -> {jobs: []}"
   }
  ],
  "outcome": "Root cause: missing 'dok' command on PATH · fix verified",
  "progress_label": null,
  "handoff_count": 0
 }
];

// ---------- tiny render helpers shared by the variants ----------
function dkEscape(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function dkAgo(iso) {
  if (!iso) return "";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 5) return "just now";
  if (s < 60) return Math.floor(s) + "s ago";
  if (s < 3600) return Math.floor(s/60) + "m ago";
  if (s < 86400) return Math.floor(s/3600) + "h ago";
  return Math.floor(s/86400) + "d ago";
}
function dkNum(n) { return (n == null ? 0 : n).toLocaleString("en-US"); }
