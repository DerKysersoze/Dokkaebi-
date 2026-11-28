/* ============================================================
   Dokkaebi · job-detail mockups — shared data + helpers
   Data is the REAL record for job 3549f436-… as returned by
   GET /api/v1/jobs/{id} and /api/v1/jobs/{id}/context (context_get).
   ============================================================ */

const JOB = {
  id: "3549f436-a048-4dab-a0e4-b62f09c02a42",
  task: "Fix LM Studio MCP client connection failure for the Dokkaebi MCP server (stdio), verify end-to-end, then wipe test data and re-establish clean credentials",
  status: "completed",
  progress: 100,
  repo: "Proj-dokkaebi",
  branch: "",
  user: "bionic",
  agent: { name: "bionic", provider: "lmstudio", model: "bionic-agent" },
  headline: "Final diff attached",
  digest_model: "template",
  tokens_in: 0, tokens_out: 0, cost_usd: 0,
  created_at: "2026-11-21T01:24:31",
  updated_at: "2026-11-21T01:24:49.094809",
  finished_at: "2026-11-21T01:24:49.086962",
  code_change: null,
  context_md: null,
  handoff_chain: [],
  events: [
    {
      seq: 1, type: "system",
      text: "Job created by agent 'bionic' (lmstudio:bionic)",
      at: "2026-11-21T01:24:31",
      data: { task: "Fix LM Studio MCP client connection failure for the Dokkaebi MCP server (stdio), verify end-to-end, then wipe test data and re-establish clean credentials", repo: "Proj-dokkaebi", branch: "" },
    },
    {
      seq: 2, type: "note",
      text: "User report: MCP server 'DOKKAEBI - MCP - TESTING' failing in LM Studio Bionic with 'MCP error -32000: Connection closed'.",
      at: "2026-11-21T01:24:33",
      data: { error: "MCP error -32000: Connection closed" },
    },
    {
      seq: 3, type: "progress",
      text: "Diagnosis: client config (stdio) launched a command 'dok' that does not exist anywhere on the system, so the process exited instantly. REST API on :8100 healthy; MCP package imports cleanly in the project venv; port 8101 (HTTP mode) not in use. Proved a correct launch works: initialize handshake + tools/list from the venv python returned all 13 tools.",
      at: "2026-11-21T01:24:35",
      data: { root_cause: "missing 'dok' command on PATH", api_port: 8100, tools_discovered: 13 },
    },
    {
      seq: 4, type: "error",
      text: "First config fix failed: pointed the client at the venv python with args ['-m','dokkaebi_mcp'], but the LM Studio UI persists the args field as a single JSON string literal, so python.exe was invoked with one literal argument and exited with \"can't open file '[\\\"-m\\\", \\\"dokkaebi_mcp\\\"]'\" -> connection closed again. Direct edits to the client config and a PATH shim in ~/.lmstudio/bin were both blocked (protected application data).",
      at: "2026-11-21T01:24:38",
      data: { symptom: "can't open file", blocked_paths: ["C:\\Users\\Nicho\\.lmstudio\\bin", "C:\\Users\\Nicho\\.lmstudio\\apps\\bionic\\.internal"] },
    },
    {
      seq: 5, type: "decision",
      text: "Chosen fix: a zero-argument stdio launcher script 'dok.cmd' in the project root. It cd's to the project, sets PYTHONPATH (the package is not pip-installed and is cwd-dependent), DOKKAEBI_TOKEN, DOKKAEBI_DATABASE_URL, then runs the venv python with '-m dokkaebi_mcp'. It deliberately ignores any args the client passes, making it immune to the UI's args serialization quirk. Verified the exact broken launch (wrapper + the mangled single-string arg) completes the full MCP handshake and lists all 13 tools from a foreign working directory.",
      at: "2026-11-21T01:24:40",
      data: { artifact: "dok.cmd", why: "client args field stores one literal string; package import is cwd-dependent" },
    },
    {
      seq: 6, type: "progress",
      text: "Server confirmed live after user pointed the client at dok.cmd and reconnected: get_mcp_info listed all 13 tools, and a real tool call (job_list) round-tripped through auth -> REST gateway :8100 -> sqlite. Full chain green: MCP client -> stdio launcher -> python MCP server -> REST API -> DB.",
      at: "2026-11-21T01:24:42",
      data: { status: "connected", tools: 13, smoke_call: "job_list -> {jobs: []}" },
    },
    {
      seq: 7, type: "note",
      text: "Cleanup on request: wiped all test data (single transaction) — users 5->0, agents 8->0, jobs 17->0, events 125->0, worker_queue 326->0, summaries 16->0, context_snapshots 6->0, code_changes 9->0, review_comments 6->0. Schema version (alembic_version) preserved. Created fresh user 'bionic' with a new token and updated dok.cmd to carry it. This job is the first record in the clean database.",
      at: "2026-11-21T01:24:45",
      data: { tables_cleared: 9, fresh_user: "bionic", token_rotated: true },
    },
    {
      seq: 8, type: "artifact",
      text: "Final diff attached",
      at: "2026-11-21T01:24:49",
      data: {
        diff: "diff --git a/dok.cmd b/dok.cmd\nnew file mode 100644\n--- /dev/null\n+++ b/dok.cmd\n@@ -0,0 +1,8 @@\n+@echo off\n+rem Dokkaebi MCP stdio launcher (used by LM Studio MCP client).\n+rem Ignores any args passed so it works regardless of how the client serializes them.\n+cd /d D:\\AI_dev\\Proj-dokkaebi\n+set \"PYTHONPATH=D:\\AI_dev\\Proj-dokkaebi\"\n+set \"DOKKAEBI_TOKEN=dkb__KKL...(redacted)\"\n+set \"DOKKAEBI_DATABASE_URL=sqlite:///D:/AI_dev/Proj-dokkaebi/dokkaebi.db\"\n+\"D:\\AI_dev\\Proj-dokkaebi\\.venv\\Scripts\\python.exe\" -m dokkaebi_mcp\n",
        diff_truncated: false,
      },
    },
    {
      seq: 9, type: "system",
      text: "Completed. Fixed the LM Studio Bionic <-> Dokkaebi MCP stdio connection (root cause: client launched a nonexistent 'dok' command, then a UI quirk stored args as one literal string). Solution: a zero-arg launcher dok.cmd in the project root that sets cwd, PYTHONPATH, DOKKAEBI_TOKEN and DB URL and ignores client args. Verified end-to-end (handshake + 13 tools + live job_list). Then wiped all 9 test-data tables and rotated to a fresh 'bionic' user/token; this job is the first record in the clean DB.",
      at: "2026-11-21T01:24:49",
      data: {},
    },
  ],
};

/* ---- phases: how this job's event stream reads as a story ----
   (design proposal: derive from event type + seq; the API could
   return this, or the frontend computes it) */
const PHASES = [
  { id: "intake",       n: "01", label: "Intake",       tone: "zinc",   seqs: [1, 2],
    summary: "Job created by agent bionic; the user reported the failure they were seeing." },
  { id: "diagnosis",    n: "02", label: "Diagnosis",    tone: "em",     seqs: [3],
    summary: "Root cause identified — and a correct launch was proven to work before changing anything." },
  { id: "blocker",      n: "03", label: "Blocker",      tone: "rose",   seqs: [4],
    summary: "First fix attempt failed: a client quirk mangled the args, and protected paths blocked the obvious workarounds." },
  { id: "decision",     n: "04", label: "Decision",     tone: "sky",    seqs: [5],
    summary: "Chosen fix: a zero-argument stdio launcher (dok.cmd) that is immune to the args quirk by design." },
  { id: "verification", n: "05", label: "Verification", tone: "em",     seqs: [6],
    summary: "Full chain verified live: MCP client → launcher → MCP server → REST API → DB." },
  { id: "cleanup",      n: "06", label: "Cleanup",      tone: "amber",  seqs: [7],
    summary: "All test data wiped in one transaction; fresh user + token issued. This job is the first record in the clean DB." },
  { id: "result",       n: "07", label: "Result",       tone: "em",     seqs: [8, 9],
    summary: "Job completed with the final diff attached." },
];

const TONE = {
  em:   { c: "var(--em)",     bg: "var(--em-bg)" },
  sky:  { c: "var(--sky)",    bg: "var(--sky-bg)" },
  rose: { c: "var(--rose)",   bg: "var(--rose-bg)" },
  amber:{ c: "var(--amber)",  bg: "var(--amber-bg)" },
  zinc: { c: "var(--t3)",     bg: "var(--panel-deep)" },
};

const EVENT_META = {
  system:    { icon: "◈", cls: "system" },
  progress:  { icon: "▸", cls: "progress" },
  decision:  { icon: "◆", cls: "decision" },
  tool_call: { icon: "⚙", cls: "tool_call" },
  artifact:  { icon: "▣", cls: "artifact" },
  error:     { icon: "✕", cls: "error" },
  handoff:   { icon: "⇄", cls: "handoff" },
  note:      { icon: "▹", cls: "note" },
};

const FACT_LABELS = {
  root_cause: "Root cause", api_port: "API port", tools_discovered: "Tools discovered",
  symptom: "Symptom", blocked_paths: "Blocked paths", artifact: "Artifact", why: "Why",
  status: "Status", tools: "Tools", smoke_call: "Smoke call",
  tables_cleared: "Tables cleared", fresh_user: "Fresh user", token_rotated: "Token rotated",
  error: "Error",
};
const FACT_SKIP = new Set(["task", "repo", "branch", "diff", "diff_truncated"]);

/* ---------------- helpers ---------------- */
function esc(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}
function ago(iso) {
  if (!iso) return "";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}
function clock(iso) {
  return new Date(iso).toLocaleTimeString([], { hour12: false });
}
function dur(a, b) {
  const s = Math.round((new Date(b) - new Date(a)) / 1000);
  if (s < 60) return `${s}s`;
  return `${Math.floor(s / 60)}m ${s % 60}s`;
}
function evBySeq(seq) { return JOB.events.find((e) => e.seq === seq); }
function phaseEvents(p) { return p.seqs.map(evBySeq).filter(Boolean); }
function phaseArtifacts(p) {
  return phaseEvents(p).filter((e) => e.type === "artifact" && e.data && e.data.diff);
}

/* event.data → human key/value rows (the "more detail" upgrade) */
function factsOf(ev) {
  const d = ev.data || {};
  const out = [];
  for (const [k, v] of Object.entries(d)) {
    if (FACT_SKIP.has(k) || v === null || v === "") continue;
    out.push([FACT_LABELS[k] || k.replace(/_/g, " "), v]);
  }
  return out;
}
function factVal(v) {
  if (Array.isArray(v))
    return v
      .map((x) => {
        x = String(x);
        return /[\\:]/.test(x) ? `<span class="path">${esc(x)}</span>` : `<code>${esc(x)}</code>`;
      })
      .join(" · ");
  if (v === true) return "yes";
  if (v === false) return "no";
  return `<code>${esc(v)}</code>`;
}
function kvHtml(ev) {
  const rows = factsOf(ev);
  if (!rows.length) return "";
  return `<div class="kv">` + rows.map(([k, v]) => `<div class="kv-row"><span class="kv-k">${esc(k)}</span><span class="kv-v">${factVal(v)}</span></div>`).join("") + `</div>`;
}

function renderDiff(text) {
  let add = 0, del = 0;
  const html = (text || "")
    .split("\n")
    .map((l) => {
      let c = "dl-ctx";
      if (l.startsWith("+++") || l.startsWith("---") || l.startsWith("@@")) c = "dl-hunk";
      else if (l.startsWith("+")) { c = "dl-add"; add++; }
      else if (l.startsWith("-")) { c = "dl-del"; del++; }
      return `<div class="${c}">${esc(l) || " "}</div>`;
    })
    .join("");
  return { html, add, del };
}
let __DIFF_SEQ = 0;
function diffBlock(text) {
  const d = renderDiff(text);
  const file = (text.match(/^diff --git a\/\S+ b\/(\S+)/m) || [])[1] || "";
  window.__DIFFS = window.__DIFFS || {};
  const id = "d" + ++__DIFF_SEQ;
  window.__DIFFS[id] = text;
  return (
    `<div class="diffhead">` +
    (file ? `<span class="file">${esc(file)}</span>` : "") +
    `<span class="diffstat"><span class="add">+${d.add}</span> <span class="del">−${d.del}</span></span>` +
    `<span style="flex:1"></span>` +
    `<button class="btn ghost sm" onclick="copyText(this, window.__DIFFS['${id}'])">copy diff</button>` +
    `</div>` +
    `<div class="diff">${d.html}</div>`
  );
}
function badgeHtml(type) {
  const m = EVENT_META[type] || EVENT_META.system;
  return `<span class="badge ${m.cls}"><span class="ic">${m.icon}</span>${esc(type)}</span>`;
}
function evCard(ev, { showFacts = true, showRaw = true, showDiff = false } = {}) {
  const diffHtml = showDiff && ev.data && ev.data.diff ? diffBlock(ev.data.diff) : "";
  return (
    `<article class="event" id="ev-${ev.seq}" data-type="${ev.type}" data-text="${esc((ev.text || "").toLowerCase())}" data-seq="${ev.seq}">` +
    `<div class="ev-top">` +
    `<span class="muted small mono">#${ev.seq}</span>` +
    badgeHtml(ev.type) +
    `<span class="ev-time" title="${esc(ev.at)}">${clock(ev.at)}</span>` +
    `</div>` +
    `<div class="ev-text">${esc(ev.text)}</div>` +
    (showFacts ? kvHtml(ev) : "") +
    diffHtml +
    (showRaw ? `<details><summary>raw data (JSON)</summary><pre class="rawjson">${esc(JSON.stringify(ev.data || {}, null, 2))}</pre></details>` : "") +
    `</article>`
  );
}
function pillHtml(status) {
  const map = { completed: "done", active: "active", failed: "failed", handoff: "handoff", paused: "" };
  return `<span class="pill ${map[status] || ""}"><span class="dot"></span>${esc(status)}</span>`;
}
function statsHtml() {
  return [
    ["duration", dur(JOB.created_at, JOB.finished_at || JOB.updated_at)],
    ["events", JOB.events.length],
    ["errors", JOB.events.filter((e) => e.type === "error").length],
    ["artifacts", JOB.events.filter((e) => e.data && e.data.diff).length],
    ["tokens in", JOB.tokens_in.toLocaleString()],
    ["tokens out", JOB.tokens_out.toLocaleString()],
    ["cost", `$${(JOB.cost_usd || 0).toFixed(2)}`],
  ]
    .map(([k, v]) => `<div class="stat"><span class="k">${k}</span><span class="v">${v}</span></div>`)
    .join("");
}
function heroMetaHtml() {
  return (
    `<span class="chip"><b>${esc(JOB.agent.name)}</b> ${esc(JOB.agent.provider)} · ${esc(JOB.agent.model)}</span>` +
    `<span class="chip">user · <b>${esc(JOB.user)}</b></span>` +
    `<span class="chip"><b>${esc(JOB.repo)}</b></span>` +
    `<span class="chip">${esc(new Date(JOB.created_at).toLocaleString())}</span>` +
    `<span class="chip">ran <b>${dur(JOB.created_at, JOB.finished_at || JOB.updated_at)}</b></span>` +
    `<span class="chip"><b>${JOB.tokens_in.toLocaleString()}</b> in / <b>${JOB.tokens_out.toLocaleString()}</b> out</span>` +
    `<span class="chip"><b>$${(JOB.cost_usd || 0).toFixed(2)}</b></span>`
  );
}
function copyText(btn, text) {
  const done = () => {
    if (!btn) return;
    const o = btn.textContent;
    btn.textContent = "copied ✓";
    setTimeout(() => (btn.textContent = o), 1300);
  };
  const fb = () => {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch (e) {}
    ta.remove();
    done();
  };
  if (navigator.clipboard && navigator.clipboard.writeText)
    navigator.clipboard.writeText(text).then(done, fb);
  else fb();
}
function phaseMarkdown(p) {
  const evs = phaseEvents(p);
  return (
    `## ${p.n} · ${p.label}\n\n${p.summary}\n\n` +
    evs.map((e) => `### [${e.type}] ${e.text}\n\n${JSON.stringify(e.data || {}, null, 2)}\n`).join("\n")
  );
}
function jobLink() {
  return (location.origin.startsWith("http://localhost") ? location.origin : "http://localhost:3000") + `/job/${JOB.id}`;
}
