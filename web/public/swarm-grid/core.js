/* ============================================================================
   Swarm-comfy mockups — shared engine (mockups only, NOT app code)
   A tiny ComfyUI-style graph surface: groups (projects/buckets) + nodes (jobs)
   + spline wires + pan/zoom + dock drag-assign + share manager + boards.
   Data is a realistic seed drawn from the live DB (projects/jobs/agents/users).
   ========================================================================== */
/* WEB BUILD (web/public/swarm-grid/core.js) — the verified mockup engine
   (docs/mockups/swarm-comfy; spec oracle verify_i3.py 157/157) embedded in the
   Dokkaebi web app. When window.SWARM_LIVE is set, mutations route through
   window.SwarmBridge (real API, see web/components/swarm/grid/SwarmGridShell.tsx);
   the mock fallbacks below are untouched, so the standalone mockups keep passing. */
"use strict";

const NODE_W = 224, NODE_H = 106;

/* ── work-type palette (ComfyUI node colors: dark tint body + lighter border) ── */
const TYPE = {
  code:     { bg: "#2f4a66", name: "code" },
  writing:  { bg: "#5a4630", name: "writing" },
  research: { bg: "#3a5535", name: "research" },
  data:     { bg: "#4a3a5a", name: "data" },
  ops:      { bg: "#5a3f2f", name: "ops" },
  review:   { bg: "#55304a", name: "review" },
  support:  { bg: "#2f5550", name: "support" },
  planning: { bg: "#4a4a4a", name: "planning" },
  debug:    { bg: "#55502f", name: "debug" },
  custom:   { bg: "#444444", name: "custom" },
};
const STATUS = {
  active:   { label: "active",   cls: "st-active",   dot: "var(--link-active)" },
  handoff:  { label: "handoff",  cls: "st-handoff",  dot: "var(--warn)" },
  completed:{ label: "done",     cls: "st-completed",dot: "#3f6252" },
  failed:   { label: "failed",   cls: "st-failed",   dot: "var(--bad)" },
};

/* ── board theme — the CURRENT swarm board's palette (UI-only mock) ────────
   Evidence: web/components/swarm/SwarmView.tsx (circle skin radial-gradients,
   cyan live glow rgba(34,211,238,.65), violet share chips, job chips
   border-zinc-800 bg-zinc-950/80), web/app/globals.css (#09090b body, stream
   dash + breathe keyframes), web/components/ui.tsx STATUS dots (active
   emerald-400 / handoff sky-400 / completed emerald-500 / failed rose-400),
   web/lib/workflows.ts WORKFLOW_META icons + TONE_COLOR hexes. */
const TONE_HEX = { em: "#34d399", rose: "#fb7185", sky: "#38bdf8", amber: "#fbbf24", violet: "#a78bfa", zinc: "#a1a1aa" };
const WTYPE = {
  code:     { icon: "</>", tone: "em" },
  debug:    { icon: "⌗",  tone: "rose" },
  research: { icon: "⌕",  tone: "sky" },
  writing:  { icon: "✎",  tone: "amber" },
  data:     { icon: "▤",  tone: "violet" },
  ops:      { icon: "⚙",  tone: "amber" },
  review:   { icon: "✓",  tone: "sky" },
  support:  { icon: "✉",  tone: "zinc" },
  planning: { icon: "◈",  tone: "zinc" },
  custom:   { icon: "•",  tone: "zinc" },
};
const BOARD_DOT = { active: "#34d399", handoff: "#38bdf8", completed: "#10b981", paused: "#a1a1aa", failed: "#fb7185" };
const bdot = (s) => BOARD_DOT[s] || BOARD_DOT.paused;
const wmeta = (t) => WTYPE[t] || WTYPE.custom;

/* ── seed data (names/statuses/agents from dokkaebi.db, 2026-11-29) ───────── */
function seed() {
  const J = (id, task, status, workType, agent, updated, extra = {}) =>
    ({ id, task, status, workType, agent, model: extra.model || "bionic-local",
       tokensIn: extra.ti ?? 18400, tokensOut: extra.to ?? 9200, updated,
       home: extra.home ?? null, sharedWith: extra.sw ?? [], handoffTo: extra.next ?? null,
       progress: extra.progress ?? 0 });
  const P = (id, name, kind, goal, color, x, y, w, h, members, jobs, extra = {}) =>
    ({ id, name, kind, goal, color, x, y, w, h, members, jobs, sort: extra.sort ?? "updated",
       locked: !!extra.locked, deleted: !!extra.deleted });

  const projects = {
    active: [
      P("p-dev", "Dokkaebi DEV", "project", "Keep the platform moving: API, MCP, web, worker.", "#5a8ac2", 60, 60, 520, 300,
        [{ u: "bionic", r: "owner" }, { u: "demo", r: "member" }],
        [
          J("j1", "Gateway: stream WS events to board (debounced refetch)", "active", "code", "bionic-agent", "4m ago", { progress: 0.62, ti: 42100, to: 11800 }),
          J("j2", "MCP tool: read_file_lines — line + char paging", "active", "code", "bionic-agent", "1h ago", { progress: 0.28 }),
          J("j3", "Worker: resume handoff — context.md + diff snapshot", "completed", "code", "p2-page-test", "3h ago"),
          J("j4", "Review: swarm v2 regression pass (29/29 → 27/29)", "handoff", "review", "bionic", "2h ago", { next: "j3" }),
        ], {}),
      P("p-uiqol", "UI QOL", "project", "Quality-of-life fixes for the board + swarm surface.", "#5fae6e", 640, 60, 520, 300,
        [{ u: "bionic", r: "owner" }],
        [
          J("j5", "Board: filters actually apply (ghost, not remove)", "completed", "code", "p2-page-test", "6h ago"),
          J("j6", "Swarm: legend starts collapsed (ⓘ chip)", "completed", "code", "p3-rename-ui", "1d ago"),
          J("j7", "Fix: toast UNDO keeps the job's home on undo", "active", "debug", "p4-tok-cue", "22m ago", { progress: 0.81, ti: 9800, to: 4100 }),
          J("j8", "Rename: one code path, two entry points", "completed", "planning", "p3-rename-ui", "2d ago"),
          J("j9", "Support: onboarding hint for first job", "completed", "support", "bionic-agent", "4d ago"),
        ], {}),
      P("p-skel", "skelevra updates", "project", "Keep the skelevra fork current with upstream releases.", "#8a6ac2", 1220, 60, 520, 300,
        [{ u: "bionic", r: "owner" }],
        [
          J("j10", "Plan and build a web-based RESTEasy mock server", "active", "planning", "bionic-agent", "12m ago", { progress: 0.44, ti: 61200, to: 22400 }),
          J("j11", "Review and resolve bug: dashboard login as bionic", "completed", "debug", "bionic-agent", "2d ago"),
          J("j12", "Create real-app screenshots (headless Edge + CDP)", "completed", "writing", "bionic-agent", "3d ago"),
        ], {}),
      P("p-auth", "auth", "project", "Login, tokens, OTPs, view-as — the door to the app.", "#c2854a", 60, 420, 520, 300,
        [{ u: "bionic", r: "owner" }, { u: "admin", r: "member" }],
        [
          J("j13", "Fix: admin/admin login failed on dev DB (legacy pw)", "completed", "debug", "bionic-agent", "5d ago"),
          J("j14", "Design + implement Admin 'User admin' section", "completed", "planning", "bionic-agent", "5d ago"),
          J("j15", "Reauth flow: token revocation on password reset", "handoff", "code", "bionic-agent", "1h ago"),
        ], {}),
      P("p-pdf", "PDF report redesign", "project", "Reports that read like they were written by a human.", "#b05a8a", 640, 420, 520, 250,
        [{ u: "bionic", r: "owner" }],
        [
          J("j16", "report.js: HEADING_ALIASES (shared with → collaborators)", "active", "writing", "bionic-agent", "38m ago", { progress: 0.17 }),
          J("j17", "Ludicrous level: full structured record, no LLM", "completed", "planning", "bionic-agent", "1w ago"),
        ], {}),
      P("p-token", "Token API reconfig project", "project", "Tokens: scopes, revocation, view-as backup.", "#4aa8a0", 1220, 420, 520, 250,
        [{ u: "bionic", r: "owner" }],
        [
          J("j18", "Token reissue: keep backup until new one is used", "completed", "debug", "bionic-agent", "6d ago"),
          J("j19", "P4 token cue job — cue copy on reissue", "active", "planning", "p4-tok-cue", "3h ago", { progress: 0.9 }),
        ], {}),
      P("p-mcp", "mcp-overarching", "project", "MCP guardrails + plan for the tool surface.", "#8aa64a", 1800, 60, 520, 300,
        [{ u: "bionic", r: "owner" }],
        [
          J("j20", "MCP guardrails bughunt (5 findings, 3 fixed)", "completed", "research", "bionic-agent", "1w ago"),
          J("j21", "Plan: skill-serving over MCP (dokkaebi-skill.zip)", "active", "planning", "bionic-agent", "50m ago", { progress: 0.33, ti: 55400, to: 18900 }),
        ], {}),
      P("p-gh", "github-publish", "project", "Publish pipeline for the public repo (docs + logo).", "#b05a5a", 1800, 420, 520, 300,
        [{ u: "bionic", r: "owner" }],
        [
          J("j22", "Follow-up: commit + push the docs trim (62 files)", "completed", "ops", "bionic-agent", "2d ago"),
          J("j23", "Center the logo on the release notes page", "completed", "ops", "bionic-agent", "2d ago"),
          J("j24", "Scaffold the clean publish folder", "completed", "ops", "bionic-agent", "2d ago"),
        ], {}),
      /* scale demo for mockup B: 8 jobs → capped at 6 + “+N more…” */
      P("p-bulk", "Release train (bulk ops)", "project", "Weekly release hygiene: builds, tags, notes.", "#6a8a4a", 2380, 60, 520, 300,
        [{ u: "bionic", r: "owner" }],
        [
          J("j40", "Build: weekly release 2026-W47 — tag + notes", "completed", "ops", "bionic-agent", "1w ago"),
          J("j41", "Build: weekly release 2026-W46 — tag + notes", "completed", "ops", "bionic-agent", "2w ago"),
          J("j42", "Build: weekly release 2026-W45 — tag + notes", "completed", "ops", "bionic-agent", "3w ago"),
          J("j43", "Changelog: consolidate W45–W47 into release notes", "active", "writing", "bionic-agent", "2h ago", { progress: 0.55 }),
          J("j44", "Tag: v0.9.4-rc2 → verify + publish", "completed", "ops", "bionic-agent", "4d ago"),
          J("j45", "Docs: versioned API diff (v0.9.3 → v0.9.4)", "completed", "writing", "bionic-agent", "5d ago"),
          J("j46", "Build: hotfix 2026-11-24 (WS debounce)", "completed", "ops", "bionic-agent", "6d ago"),
          J("j47", "Notes: draft v0.9.5 milestone summary", "handoff", "planning", "bionic-agent", "1d ago"),
        ], {}),
      /* mutual-swarm = job bucket (no goal — by design) */
      P("p-mut", "MUTUAL-SWARM", "mutual", null, "#7c5cbf", 640, 730, 520, 250,
        [{ u: "bionic", r: "owner" }, { u: "demo", r: "member" }],
        [
          J("j25", "Logo swap: replace old dev logo with dok_logo-live everywhere", "active", "custom", "bionic-agent", "8m ago", { progress: 0.5, sw: ["p-dev", "p-uiqol"] }),
          J("j26", "Mermaid diagram: flow-board render spec", "completed", "code", "bionic-agent", "3d ago", { sw: ["p-dev"] }),
        ], {}),
      P("p-mut2", "test-mutual-proj-code-only", "mutual", null, "#7c5cbf", 1220, 730, 520, 200,
        [{ u: "bionic", r: "owner" }],
        [
          J("j27", "Code-only filter bucket (work-type allowlist)", "completed", "planning", "bionic-agent", "5d ago"),
        ], {}),
    ],
    delivered: [
      P("p-owh", "SWARM OVERWHELMING", "project", "Stress surface: 40 circles, 200 chips.", "#5a8ac2", 120, 120, 520, 250,
        [{ u: "bionic", r: "owner" }],
        [J("j28", "Generate 200-card fixture + perf notes", "completed", "planning", "bionic-agent", "2w ago")], { locked: true }),
      P("p-mer", "mermaid-diagram-project", "project", "Mermaid flow-board render.", "#5fae6e", 700, 120, 520, 250,
        [{ u: "bionic", r: "owner" }],
        [J("j29", "Render dokkaebi-flow-board.md as SVG", "completed", "code", "bionic-agent", "2w ago")], { locked: true }),
    ],
    archived: [
      P("a-stp", "Swarm Test Project", "project", "v1 regression fixture (29/29).", "#8a6ac2", 120, 120, 520, 200,
        [{ u: "bionic", r: "owner" }, { u: "demo", r: "member" }],
        [J("j30", "v1 phase4 regression: pips + shared trait", "completed", "review", "bionic-agent", "3w ago")]),
      P("a-test", "test", "project", null, "#c2854a", 700, 120, 520, 200,
        [{ u: "bionic", r: "owner" }],
        [J("j31", "P5 drag fixture job", "active", "planning", "p5-drag", "3w ago", { progress: 0.4 })]),
      P("a-p2", "P2 Page Test", "project", "Pagination fixture (8 cards × N).", "#4aa8a0", 1280, 120, 520, 250,
        [{ u: "bionic", r: "owner" }],
        [J("j32", "P2 page job 9", "active", "planning", "p2-page-test", "3w ago", { progress: 0.7 })]),
    ],
  };

  const unsorted = [
    J("u1", "remote e2e", "completed", null, "e2e", "1m ago", { model: "remote" }),
    J("u2", "remote e2e (retry)", "active", null, "e2e", "2m ago", { progress: 0.2, model: "remote" }),
    J("u3", "Research: ComfyUI frontend graph engine — visual language notes", "active", "research", "bionic-agent", "30m ago", { progress: 0.35 }),
    J("u4", "Data: token usage report for the last quarter", "handoff", "data", "bionic-agent", "2h ago"),
    J("u5", "Write: release notes for dokkaebi-skill v2", "completed", "writing", "bionic-agent", "5h ago"),
  ];

  // keep the job.home field consistent with the group that holds the job
  for (const list of Object.values(projects))
    for (const p of list) for (const j of p.jobs) j.home = p.id;

  return { projects, unsorted };
}

let S = null; // app state (set by init)

/* ── LIVE BRIDGE (web build) ────────────────────────────────────────────────
   In the web app `window.SWARM_LIVE` is set before init and
   `window.SwarmBridge` provides real API-backed operations
   (SwarmGridShell.tsx). Mutation sites take the bridge path first; the mock
   fallbacks stay so the standalone mockups (docs/mockups/swarm-comfy) are
   unaffected. */
const BR = () => (typeof window !== "undefined" ? window.SwarmBridge : null);
const READONLY_MSG = `<b>403</b> — read-only (view-as): writes are refused`;
const LIVE_ERR = (e) => `⚠ ${esc((e && e.message) || String(e))}`;
const UNDO_FAIL = () => toast("undo failed — see the API log");

/* ── helpers ─────────────────────────────────────────────────────────────── */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmtTok = (n) => (n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1) + "k" : String(n));

function findProject(nameOrId) {
  for (const list of Object.values(S.data.projects))
    for (const p of list) if (p.id === nameOrId || p.name === nameOrId) return p;
  return null;
}
function findJob(id) {
  for (const list of Object.values(S.data.projects))
    for (const p of list) for (const j of p.jobs) if (j.id === id) return j;
  return S.data.unsorted.find((j) => j.id === id) || null;
}
function homeOf(job) { return job.home ? findProject(job.home) : null; }
function jobsFor(project) { // member jobs + shared-in (from buckets this project consumes)
  const sharedIn = [];
  for (const list of Object.values(S.data.projects))
    for (const p of list) if (p.kind === "mutual")
      for (const j of p.jobs) if ((j.sharedWith || []).includes(project.id)) sharedIn.push({ job: j, from: p });
  return { members: project.jobs, sharedIn };
}
function projectIsLive(p) { return p.jobs.some((j) => j.status === "active" || j.status === "handoff"); }
function sharedInCount(p) {
  let n = 0;
  for (const list of Object.values(S.data.projects))
    for (const b of list) if (b.kind === "mutual")
      for (const j of b.jobs) if ((j.sharedWith || []).includes(p.id)) n++;
  return n;
}

/* ── toasts + undo ───────────────────────────────────────────────────────── */
function toast(msg, opts = {}) {
  const box = $("#toasts");
  const el = document.createElement("div");
  el.className = "toast";
  el.innerHTML = `<span>${msg}</span>`;
  if (opts.undo) {
    const b = document.createElement("button");
    b.className = "act"; b.textContent = "UNDO";
    b.onclick = () => { opts.undo(); el.remove(); };
    el.appendChild(b);
  }
  box.appendChild(el);
  setTimeout(() => el.remove(), opts.ttl ?? 5200);
}

/* ── context menu / popovers ─────────────────────────────────────────────── */
function closePopovers() { $("#ctx").style.display = "none"; $$(".pop").forEach((p) => (p.style.display = "none")); }
function ctxMenu(items, x, y) {
  const m = $("#ctx");
  m.innerHTML = "";
  for (const it of items) {
    if (it === "-") { const s = document.createElement("div"); s.className = "sep"; m.appendChild(s); continue; }
    if (typeof it === "string") { const h = document.createElement("div"); h.className = "hd"; h.textContent = it; m.appendChild(h); continue; } // ANY string item is a section header ("#PROJECT", "#BUCKET ⇌", "#CANVAS") — the old `=== "#"` check let real headers through and they rendered as buttons with an undefined label (user-reported 2026-11-30)
    const d = document.createElement("div");
    d.className = "ci" + (it.danger ? " danger" : "");
    d.innerHTML = `<span style="width:16px;display:inline-block;text-align:center">${it.icon || ""}</span><span>${it.label}</span>`;
    d.onclick = () => { closePopovers(); it.fn && it.fn(); };
    m.appendChild(d);
  }
  m.style.display = "block";
  const r = m.getBoundingClientRect();
  m.style.left = Math.min(x, innerWidth - r.width - 8) + "px";
  m.style.top = Math.min(y, innerHeight - r.height - 8) + "px";
}

function openPop(html, x, y) {
  closePopovers();
  let p = $("#sharepop");
  if (!p) {
    p = document.createElement("div");
    p.id = "sharepop"; p.className = "pop"; document.body.appendChild(p);
  }
  p.innerHTML = html;
  p.style.display = "block";
  const r = p.getBoundingClientRect();
  p.style.left = Math.min(x, innerWidth - r.width - 12) + "px";
  p.style.top = Math.min(y, innerHeight - r.height - 12) + "px";
  return p;
}

/* ── share-project manager (rule 4) ──────────────────────────────────────── */
function shareManager(project, anchorX, anchorY) {
  const p = findProject(project);
  const memHTML = p.members.map((m) => `
    <div class="mem ${m.r === "owner" ? "pinned" : ""}" data-u="${esc(m.u)}">
      <span class="pip ${m.r === "owner" ? "owner" : ""}" style="margin-left:0">${esc(m.u[0].toUpperCase())}</span>
      <span class="who">${esc(m.u)}</span>
      ${m.r === "owner" ? '<span class="pin">🔒 owner</span>' : ''}
      <button class="rm" title="${m.r === "owner" ? "owner is pinned" : "remove"}">✕</button>
      <span class="role">${m.r}</span>
    </div>`).join("");
  const el = openPop(`
    <h4>⇄ Share project — “${esc(p.name)}”</h4>
    <div class="hint">Shared projects wear the double-ring + member pips (v1 spec,
    <code>docs/project-swarm.md:184-188</code>; restore plan in
    <code>docs/sharing-restore-plan.md</code>). Owner is pinned.</div>
    <div class="mems">${memHTML}</div>
    <div class="row" style="margin-top:8px">
      <input id="memadd" type="text" placeholder="add by username… (try: nic / demo / ghost)" />
      <button class="btn primary" id="memaddbtn">Add</button>
    </div>
    <div class="acts">
      <button class="btn" id="popclose">Close</button>
    </div>`, anchorX, anchorY);

  el.querySelectorAll(".rm").forEach((b) => {
    b.onclick = () => {
      const u = b.closest(".mem").dataset.u;
      const m = p.members.find((x) => x.u === u);
      if (!m) return;
      if (m.r === "owner") return toast(`<b>403</b> — owner is pinned (server rule, <code>core/projects.py:312-340</code>)`);
      if (BR()) {
        const bb = BR();
        if (bb.readOnly) return toast(READONLY_MSG);
        bb.removeMember(p.name, u)
          .then(() => bb.refresh())
          .then(() => toast(`removed <b>${esc(u)}</b> from “${esc(p.name)}”`, {
            undo: () => bb.addMember(p.name, u).then(() => bb.refresh()).catch(UNDO_FAIL),
          }))
          .catch((e) => toast(LIVE_ERR(e)));
        return;
      }
      p.members = p.members.filter((x) => x.u !== u);
      toast(`removed <b>${esc(u)}</b> from “${esc(p.name)}”`, { undo: () => { p.members.push(m); render(); } });
      render();
      shareManager(p.id, el.offsetLeft, el.offsetTop); // refresh popover (findProject expects id/name)
    };
  });
  const add = () => {
    const inp = $("#memadd", el);
    const u = inp.value.trim().toLowerCase();
    if (!u) return;
    if (u === "ghost") return toast(`<b>404</b> — unknown user “${esc(u)}” (mirrors server semantics)`);
    if (p.members.some((m) => m.u === u)) return toast(`<b>409</b> — “${esc(u)}” is already a member`);
    if (BR()) {
      const bb = BR();
      if (bb.readOnly) return toast(READONLY_MSG);
      bb.addMember(p.name, u)
        .then(() => bb.refresh())
        .then(() => toast(`added <b>${esc(u)}</b> to “${esc(p.name)}” — pips + shared ring updated`, {
          undo: () => bb.removeMember(p.name, u).then(() => bb.refresh()).catch(UNDO_FAIL),
        }))
        .catch((e) => toast(LIVE_ERR(e)));
      return;
    }
    p.members.push({ u, r: "member" });
    toast(`added <b>${esc(u)}</b> to “${esc(p.name)}” — pips + shared ring updated`, { undo: () => { p.members = p.members.filter((x) => x.u !== u); render(); } });
    render();
    shareManager(p.id, el.offsetLeft, el.offsetTop); // refresh popover (findProject expects id/name)
  };
  $("#memaddbtn", el).onclick = add;
  $("#memadd", el).addEventListener("keydown", (e) => e.key === "Enter" && add());
  $("#popclose", el).onclick = closePopovers;
}

/* ── node / group HTML ───────────────────────────────────────────────────── */
function pipsHTML(members, max = 3) {
  if (!members.length) return "";
  const shown = members.slice(0, max);
  const more = members.length - shown.length;
  let h = '<span class="pips" title="shared with ' + members.map((m) => esc(m.u) + (m.r === "owner" ? " (owner)" : "")).join(", ") + '">';
  for (const m of shown) h += `<span class="pip ${m.r === "owner" ? "owner" : ""}">${esc(m.u[0].toUpperCase())}</span>`;
  if (more > 0) h += `<span class="pip more">+${more}</span>`;
  return h + "</span>";
}

function nodeHTML(j, opts = {}) {
  const t = TYPE[j.workType] || TYPE.custom;
  const st = STATUS[j.status] || STATUS.completed;
  const sharedIn = opts.sharedIn; // { from: project }
  const sharedOut = (j.sharedWith || []).length;
  return `
  <div class="nrow"><span class="k">agent</span><span class="v">${esc(j.agent || "—")} · ${esc(j.model || "—")}</span></div>
  <div class="nrow"><span class="k">type</span><span class="v"><span class="chip">${esc(t.name)}</span></span></div>
  <div class="nrow"><span class="k">updated</span><span class="v">${esc(j.updated)} · ${fmtTok(j.tokensIn)}→${fmtTok(j.tokensOut)} tok</span></div>
  ${sharedIn ? `<div class="nrow"><span class="k">⇌ shared</span><span class="v n-share">from <b>${esc(sharedIn.from.name)}</b> (stays in bucket)</span></div>` : ""}
  ${sharedOut && !sharedIn ? `<div class="nrow"><span class="k">⇌ shared</span><span class="v n-share">used by <b>${sharedOut}</b> project${sharedOut > 1 ? "s" : ""} — move breaks links</span></div>` : ""}`;
}

function renderNode(j, opts = {}) {
  if (S && S.cfg && S.cfg.theme === "board") return renderNodeBoard(j, opts);
  return renderNodeComfy(j, opts);
}
function renderNodeComfy(j, opts = {}) {
  const t = TYPE[j.workType] || TYPE.custom;
  const st = STATUS[j.status] || STATUS.completed;
  const sharedIn = opts.sharedIn;
  const el = document.createElement("div");
  el.className = `node ${st.cls}` + (j.status === "active" ? " active" : "") + (sharedIn ? " sharedin" : "");
  el.dataset.job = j.id;
  el.style.width = NODE_W + "px";
  if (sharedIn) el.style.borderStyle = "dashed";
  el.innerHTML = `
    <div class="n-title" style="--tb:${t.bg}">
      <span class="tbox"></span><span class="tlabel">${esc(j.task)}</span><span class="tstat">${st.label}</span>
    </div>
    <div class="n-body">${nodeHTML(j, opts)}</div>
    <div class="nprog"><i style="width:${Math.round((j.progress || 0) * 100)}%"></i></div>
    <span class="slot in ${sharedIn ? "share-out" : ""}"></span><span class="slot out"></span>`;
  el.style.height = "auto";
  return el;
}
/* job card in the CURRENT board language: work-type icon + title + status dot,
   zinc-950/80 chip surface, violet ⇌ shared chips, cyan live glow when active */
function renderNodeBoard(j, opts = {}) {
  const w = wmeta(j.workType);
  const sharedIn = opts.sharedIn;
  const el = document.createElement("div");
  el.className = "node board" + (j.status === "active" ? " active" : "") + (sharedIn ? " sharedin" : "");
  el.dataset.job = j.id;
  el.style.width = NODE_W + "px";
  if (sharedIn) el.style.borderStyle = "dashed";
  el.innerHTML = `
    <div class="b-row b-r1">
      <span class="b-icon" style="color:${TONE_HEX[w.tone]}">${w.icon}</span>
      <span class="b-title">${esc(j.task)}</span>
      <span class="b-dot" style="background:${bdot(j.status)}" title="status: ${j.status}"></span>
    </div>
    <div class="b-row"><span class="b-k">agent</span><span class="b-v">${esc(j.agent || "—")} · ${esc(j.model || "—")}</span></div>
    <div class="b-row"><span class="b-k">updated</span><span class="b-v">${esc(j.updated)} · ${fmtTok(j.tokensIn)}→${fmtTok(j.tokensOut)} tok</span></div>
    ${sharedIn ? `<div class="b-row"><span class="b-k">⇌ shared</span><span class="b-v b-share">from <b>${esc(sharedIn.from.name)}</b> (stays in bucket)</span></div>` : ""}
    ${(j.sharedWith || []).length && !sharedIn ? `<div class="b-row"><span class="b-k">⇌ shared</span><span class="b-v b-share">used by <b>${j.sharedWith.length}</b> project${j.sharedWith.length > 1 ? "s" : ""} — move breaks links</span></div>` : ""}
    ${j.status === "active" ? '<div class="b-live">● live — agent working</div>' : ""}`;
  return el;
}

function renderGroup(p, board) {
  if (S.cfg.theme === "board") {
    const el = document.createElement("div");
    el.className = "group board" + (p.kind === "mutual" ? " mutual" : "") + (S.cfg.bucketsTop && p.kind === "mutual" ? " pinned" : "") + (p.members.length > 1 ? " shared" : "") + (projectIsLive(p) ? " active" : "") + (p.locked ? " locked" : "") + (board === "archived" ? " archivedb" : "");
    el.dataset.project = p.id;
    el.style.left = p.x + "px"; el.style.top = p.y + "px";
    el.style.width = p.w + "px"; el.style.height = p.h + "px";
    const liveN = p.jobs.filter((j) => j.status === "active" || j.status === "handoff").length;
    el.innerHTML = `
      <div class="g-skin"></div>
      <div class="g-head">
        <span class="g-title" title="${esc(p.name)}">${esc(p.name)}</span>
        <span class="g-chips">
          ${p.kind === "mutual" ? '<span class="chip mut">⇌ mutual</span>' : ""}
          ${p.locked ? '<span class="chip del">🔒 delivered</span>' : ""}
          ${board === "archived" ? '<span class="chip arc">archived</span>' : ""}
          ${projectIsLive(p) && !p.locked ? '<span class="chip live">● live</span>' : ""}
        </span>
        <span class="pips-wrap">${pipsHTML(p.members)}</span>
        <span class="spacer"></span>
        ${S.cfg.sortUI ? `<select class="gsort" title="sort jobs in this project">
          <option value="updated"${p.sort === "updated" ? " selected" : ""}>↓ updated</option>
          <option value="status"${p.sort === "status" ? " selected" : ""}>↓ status</option>
          <option value="agent"${p.sort === "agent" ? " selected" : ""}>↓ agent</option>
          <option value="name"${p.sort === "name" ? " selected" : ""}>A–Z</option>
        </select>` : ""}
        ${board === "active" ? '<button class="gbtn gshare" title="share project (members)">⇄</button><button class="gbtn gmore" title="more">⋮</button>' : '<button class="gbtn gmore">⋮</button>'}
      </div>
      <div class="g-sub">${p.kind === "mutual" ? "job bucket · no goal (by design)" : (p.goal ? "goal · " + esc(p.goal) : "no goal")} <span class="mono">${p.jobs.length} job${p.jobs.length === 1 ? "" : "s"}</span></div>
      <div class="g-body"></div>
      ${!p.locked ? '<div class="g-resize" title="resize"></div>' : ""}`;
    return el;
  }
  const el = document.createElement("div");
  el.className = "group" + (p.members.length > 1 ? " shared" : "") + (projectIsLive(p) ? " active" : "") + (p.locked ? " locked" : "");
  el.dataset.project = p.id;
  el.style.left = p.x + "px"; el.style.top = p.y + "px";
  el.style.width = p.w + "px"; el.style.height = p.h + "px";
  el.style.setProperty("--gc", p.color);
  const liveN = p.jobs.filter((j) => j.status === "active" || j.status === "handoff").length;
  const sharedN = sharedInCount(p);
  el.innerHTML = `
    <div class="g-head">
      <span class="g-title" title="${esc(p.name)}">${esc(p.name)}</span>
      ${p.kind === "mutual" ? '<span class="g-sub" style="color:#c9b8f0">⇌ bucket · no goal</span>' : (p.goal ? `<span class="g-sub">“${esc(p.goal)}”</span>` : '<span class="g-sub">no goal</span>')}
      <span class="pips-wrap">${pipsHTML(p.members)}</span>
      ${p.locked ? '<span class="gbtn" style="color:var(--warn)">🔒 delivered</span>' : ""}
      <span class="g-live">${liveN} live</span>
      <span class="spacer"></span>
      ${S.cfg.sortUI && board === "active" ? `<select class="gsort" title="sort jobs in this project">
        <option value="updated"${p.sort === "updated" ? " selected" : ""}>↓ updated</option>
        <option value="status"${p.sort === "status" ? " selected" : ""}>↓ status</option>
        <option value="agent"${p.sort === "agent" ? " selected" : ""}>↓ agent</option>
        <option value="name"${p.sort === "name" ? " selected" : ""}>A–Z</option>
      </select>` : ""}
      ${board === "active" ? `<button class="gbtn gshare" title="share project (members)">⇄</button><button class="gbtn gmore" title="more">⋮</button>` : `<button class="gbtn gmore">⋮</button>`}
    </div>
    <div class="g-body"></div>
    ${!p.locked ? '<div class="g-resize" title="resize"></div>' : ""}`;
  return el;
}

/* ── layout ──────────────────────────────────────────────────────────────── */
function layoutGroup(p, grid) {
  const body = p._el.querySelector(".g-body");
  const { members, sharedIn } = jobsFor(p);
  const sortFn = (a, b) => {
    const k = p.sort || "updated";
    if (k === "name") return a.task.localeCompare(b.task);
    if (k === "agent") return (a.agent || "").localeCompare(b.agent || "");
    if (k === "status") return (STATUS[a.status]?.label || "").localeCompare(STATUS[b.status]?.label || "");
    return 0; // updated: keep data order (seeded newest-first)
  };
  const all = [...members, ...sharedIn.map((s) => ({ job: s.job, sharedIn: s }))];
  const CAP = p.kind === "mutual" ? 2 : 6; // it.11 — mutual swarms (buckets) show only 2 cards
  const MAX_SHOWN = S.cfg.overflow && !p._expanded ? CAP : 99999; // B: bounded groups, “+N more jobs”
  const list = all.slice(0, MAX_SHOWN);
  body.innerHTML = "";
  const hasChip = !!(S.cfg.overflow && all.length > CAP);
  if (hasChip) {
    const gm = document.createElement("div");
    gm.className = "g-more" + (p._expanded ? " collapsed" : "");
    gm.textContent = p._expanded
      ? `− collapse (${all.length} → ${CAP} jobs)` // it.12 (user: “a button to collapse the view back”)
      : `+${all.length - CAP} more jobs — click to show`; // it.11 (user: “… X more jobs, click to show”)
    gm.style.cursor = "pointer";
    gm.onclick = (e) => { e.stopPropagation(); p._expanded = !p._expanded; p._chipReset = true; render(); }; // toggle (it.12)
    p._el.appendChild(gm);
  }
  const cols = Math.max(1, Math.floor((p.w - 18) / (NODE_W + 14)));
  let i = 0;
  const ROW = 124; // row pitch — covers the tallest node (⇌ shared-in adds an extra row)
  const TOP = S.cfg.theme === "board" ? 58 : 46; // board: goal row (g-sub) sits under the head — see core.css
  const place = (item) => {
    const j = item.job || item;
    const opts = item.sharedIn ? { sharedIn: item.sharedIn } : {};
    const col = i % cols, row = Math.floor(i / cols);
    const el = renderNode(j, opts);
    el.style.position = "absolute";
    // A: hand-placed look (deterministic jitter); B/C: strict grid
    const jx = S.cfg.jitter ? ((i * 37) % 13) - 6 : 0;
    const jy = S.cfg.jitter ? ((i * 53) % 11) - 5 : 0;
    el.style.left = 10 + col * (NODE_W + 14) + jx + "px";
    el.style.top = TOP + row * ROW + jy + "px";
    body.appendChild(el);
    i++;
  };
  for (const item of list) place(item);
  const rows = Math.ceil(i / cols) || 0;
  const needed = TOP + rows * ROW + (hasChip ? 40 : 12); // chip (expand or collapse) needs its clearance
  if (p._chipReset) { p.h = Math.min(needed, 2000); p._chipReset = false; } // it.12 — the toggle is a layout action: snap back to content size
  else if (p.h < needed && !S.dragging) p.h = Math.min(needed, 2000); // otherwise groups grow to fit (manual resize still wins)
  return { count: i };
}

/* ── group layout pass: stack groups per column so they never overlap ────── */
function settleFree() { // free-placement mode (A): only push groups that OVERLAP down — keeps user placement otherwise
  const list = S.data.projects[S.board];
  for (let pass = 0; pass < 12; pass++) {
    let moved = false;
    for (const a of list) for (const b of list) {
      if (a === b) continue;
      const ox = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
      const oy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
      if (ox > 8 && oy > 0) {
        const top = a.y <= b.y ? a : b;
        const bot = top === a ? b : a;
        bot.y = top.y + top.h + 24;
        moved = true;
      }
    }
    if (!moved) break;
  }
  for (const p of list) if (p._el) p._el.style.top = p.y + "px";
  if (S.cfg.minimap) drawMinimap();
}
function resolveGroupLayout() {
  const list = S.data.projects[S.board];
  /* C (bucketsTop): mutual swarms are pinned to a TOP ROW, left→right in creation
     order — <mutual1> <mutual2> … New buckets pushed into the list take the next
     slot automatically. Projects stack below the row. */
  const pins = S.cfg.bucketsTop && S.board === "active" ? list.filter((p) => p.kind === "mutual") : [];
  const rest = pins.length ? list.filter((p) => p.kind !== "mutual") : list;
  let y0 = 48;
  if (pins.length) {
    let x = 48;
    for (const b of pins) { b.x = x; b.y = 40; x += b.w + 28; }
    y0 = 40 + Math.max(...pins.map((b) => b.h)) + 40;
  }
  const cols = new Map();
  for (const p of rest) {
    const key = Math.round(p.x / 24) * 24;
    if (!cols.has(key)) cols.set(key, []);
    cols.get(key).push(p);
  }
  for (const arr of cols.values()) {
    arr.sort((a, b) => a.y - b.y);
    let y = y0;
    for (const p of arr) { p.y = y; y += p.h + 28; }
  }
}

/* ── wires ───────────────────────────────────────────────────────────────── */
function nodeWorldPos(el) {
  // node el → world coords (accounts for group parent)
  let x = el.offsetLeft, y = el.offsetTop, n = el;
  while (n && n !== S.world) {
    if (n.parentElement === S.world || n.classList.contains("group")) { /* group offset */ }
    n = n.parentElement;
    if (n && n.classList.contains("group")) { x += n.offsetLeft; y += n.offsetTop; }
  }
  return { x, y, w: el.offsetWidth, h: el.offsetHeight };
}
function updateWires() {
  const svg = $("#wires");
  svg.innerHTML = "";
  const board = S.board;
  const list = S.data.projects[board];
  const mk = (d, cls) => {
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", d);
    if (cls) path.setAttribute("class", cls);
    svg.appendChild(path);
    return path;
  };
  const curve = (x1, y1, x2, y2) => {
    const dx = Math.max(40, Math.abs(x2 - x1) * 0.45);
    return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
  };
  for (const p of list) {
    if (!p._el) continue;
    const pel = p._el;
    const inStrip = pel.parentNode && pel.parentNode.id === "mutrow-inner";
    // shared-out wires: bucket right edge → each consumer's left edge
    if (p.kind === "mutual") {
      if (inStrip && S.focused) continue; // it.5 — strip hidden in focus view: no wires dangling at hidden buckets
      const z = S.view.z;
      const sc = inStrip ? $("#mutrow-scroll") : null;
      // strip anchor: the bucket's LIVE screen position (pinned top row) mapped
      // into world coords, so the wire always leaves the bucket where it is seen
      const stripAnchor = (i) => {
        // strip coords are SCALED by the strip's own (capped, it.8) zoom, and the row is
        // scrolled by scrollLeft in SCREEN px — both must be applied BEFORE mapping to
        // world with the BOARD zoom, otherwise the anchor drifts off the bucket edge
        const zs = stripZ();
        const sx = (p._stripX != null ? p._stripX + p.w : p.x + p.w) * zs - (sc ? sc.scrollLeft : 0);
        const sy = (MUT_PAD + 26 + i * 18) * zs;
        return { x: (sx - S.view.x) / z, y: (sy - S.view.y) / z };
      };
      let k = 0;
      for (const j of p.jobs) {
        for (const cid of j.sharedWith || []) {
          const c = findProject(cid);
          if (!c || !c._el || S.data.projects[board].indexOf(c) < 0) { k++; continue; }
          let x1, y1;
          if (inStrip) { const a = stripAnchor(k); x1 = a.x; y1 = a.y; }
          else { x1 = p.x + p.w; y1 = p.y + 52 + k * 18; }
          const x2 = c.x, y2 = c.y + 52 + sharedInCount(c) * 4;
          const active = j.status === "active";
          mk(curve(x1, y1, x2, y2), (active ? "flow " : "") + "share");
          k++;
        }
      }
    }
    // handoff wires: job → job (next) — skipped for strip buckets (row layout)
    if (!inStrip) for (const j of p.jobs) {
      if (!j.handoffTo) continue;
      const a = pel.querySelector(`.node[data-job="${j.id}"]`);
      const b = pel.querySelector(`.node[data-job="${j.handoffTo}"]`);
      if (!a || !b) continue;
      const A = nodeWorldPos(a), B = nodeWorldPos(b);
      mk(curve(A.x + A.w, A.y + A.h / 2, B.x, B.y + B.h / 2), (j.status === "active" ? "flow " : "") + "hand");
    }
  }
  // cross-group handoffs (rare in seed) — skip: both ends must share a group
}

/* ── render ──────────────────────────────────────────────────────────────── */
function render() {
  if (!S) return;
  const world = S.world;
  world.innerHTML = "";
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.id = "wires";
  world.appendChild(svg);
  const strip = $("#mutrow-inner");
  if (strip) strip.innerHTML = "";
  const list = S.data.projects[S.board];
  const inStrip = (p) => !!strip && S.cfg.bucketsTop && S.board === "active" && p.kind === "mutual";
  for (const p of list) {
    const el = renderGroup(p, S.board);
    p._el = el;
    (inStrip(p) ? strip : world).appendChild(el);
    layoutGroup(p, S.cfg.grid);
    el.style.height = p.h + "px";
  }
  if (S.cfg.grid) {
    resolveGroupLayout();
    for (const p of list)
      if (p._el.parentNode === world) { p._el.style.left = p.x + "px"; p._el.style.top = p.y + "px"; }
  }
  else settleFree(); // A: overlap correction only — preserves free placement
  if (strip) layoutMutrow(); // slot the strip row (left→right) + scale to board zoom
  updateWires();
  applySearch();
  renderDock();
  renderRailProjects();
  layoutRail(); // it.9b — item-aware rail split (no half-cut cards at the boundary)
  if (S.cfg.minimap) drawMinimap();
  setSelProject(S.selProject || null); // it.14 — groups/rows were just recreated: re-apply the selection glow
}

/* ── rail DYNAMIC FILL, item-aware (mockup C, it.9b + it.10 priority) ──────
   The two rail sections share the rail height (CSS flex), BUT the boundary
   between them must fall on a WHOLE-ITEM edge — a card/row may never be cut
   in half at the boundary (it.9b, user-reported: “the job card at the bottom
   is cut off halfway”). When everything FITS, CSS handles it: content-sized
   sections, the last one absorbs the slack (menu fills the sidebar, it.9).
   When the content OVERFLOWS the rail, it.10's PRIORITY rule applies (user:
   “the dynamic scaling should prioritize the job cards over project cards.
   The minimum project cards it should scale to is 3, after that then the job
   cards should show the scroll bar”):
     1) the PROJECTS list keeps a MINIMUM of 3 whole rows (all rows when fewer);
     2) the INCOMING job cards take the rest of the rail — whole cards only,
        and if they don't all fit the CARDS section scrolls;
     3) when ALL cards fit, the leftover goes back to projects (whole rows,
        may exceed the 3-row minimum);
     4) whatever remains (< one whole item) stays a plain bottom gap (rail
        background), never a half-visible item.
   Item heights vary (card titles wrap → some cards are taller), so all
   allocations use EXACT cumulative item-height prefixes — pref[k] = the
   height of the first k items measured in the DOM; a uniform item×k model
   mis-snaps and leaves a half-cut item (probed + fixed, it.9b). */
function layoutRail() {
  const stage = $(".stage"), rail = $("#rail");
  if (!rail || (stage && stage.classList.contains("rail-collapsed"))) return; // it.7 — rail hidden
  const secs = [...rail.children].filter((el) => el.classList.contains("r-sec"));
  if (secs.length !== 2) return; // C has exactly two content sections (it.9)
  const H = rail.getBoundingClientRect().height - rail.querySelector(".r-top").getBoundingClientRect().height;
  const m = secs.map((sec) => {
    const body = sec.querySelector(".r-body");
    const cs = getComputedStyle(body);
    const headH = sec.querySelector(".r-head").getBoundingClientRect().height;
    const items = [...body.children];
    const g = parseFloat(cs.rowGap) || 0;
    const padT = parseFloat(cs.paddingTop) || 0, padB = parseFloat(cs.paddingBottom) || 0;
    const n = items.length;
    const hs = items.map((it) => it.getBoundingClientRect().height);
    /* cumulative body height of the FIRST k items — measured exactly, because item
       heights vary (card titles wrap → some cards are taller); a uniform
       item×k model mis-snaps and leaves a half-cut item (probed + fixed). */
    const pref = [0];
    for (let k = 1; k <= n; k++)
      /* bottom margin = the GAP when a next item exists (then the next item's top lands
         EXACTLY on the body boundary — zero peek; the CSS 8px padding would leak a
         ~2px sliver of the next card), natural padding for the last item. */
      pref.push(padT + hs.slice(0, k).reduce((s, x) => s + x, 0) + (k - 1) * g + (k < n ? g : padB));
    const secH = (k) => headH + 1 + pref[k]; // +1px = the section's bottom border
    const maxK = (budget) => { let k = 0; while (k < n && secH(k + 1) <= budget + 0.5) k++; return k; };
    return { sec, headH, n, secH, maxK, full: secH(n) };
  });
  const [a, b] = m;
  if (a.full + b.full <= H) { // FITS — CSS handles it (content-sized, last section absorbs the slack)
    rail.classList.remove("rail-snap");
    a.sec.style.height = ""; b.sec.style.height = "";
    return;
  }
  // a COLLAPSED section (it.6) claims only its header — the visible section
  // owns all the rail space (no dead space under the collapsed header).
  const cIdx = m.findIndex((x) => x.sec.classList.contains("inc-collapsed"));
  if (cIdx >= 0) {
    const c = m[cIdx], o = m[1 - cIdx];
    const h = c.secH(0); // header + border (the collapsed body is display:none)
    let kO = o.maxK(H - h);
    if (o.n && kO < 1) kO = 1;
    rail.classList.add("rail-snap");
    c.sec.style.height = h + "px";
    o.sec.style.height = o.secH(kO) + "px";
    return;
  }
  // OVERFLOW — it.10 priority (user: “the dynamic scaling should prioritize
  // the job cards over project cards. The minimum project cards it should
  // scale to is 3, after that then the job cards should show the scroll bar”):
  //  1) the PROJECTS list keeps a MINIMUM of 3 whole rows (all rows when fewer);
  //  2) the INCOMING job cards take the rest of the rail — whole cards only,
  //     and if they don't all fit the CARDS section scrolls (the boundary
  //     lands on a whole-card edge — never a half card);
  //  3) when ALL cards fit, the leftover goes back to projects (whole rows,
  //     may exceed the 3-row minimum);
  //  4) whatever remains (< one whole item) stays a plain bottom gap — never
  //     a half-visible item (it.9b rule, unchanged).
  const cards = a, rows = b;
  const MIN_ROWS = rows.n ? Math.min(rows.n, 3) : 0; // the 3-row floor (all rows when fewer)
  const hRmin = rows.secH(MIN_ROWS);
  let kC = cards.maxK(H - hRmin);
  if (cards.n && kC < 1) kC = 1; // at least one whole card when there is one
  if (kC < cards.n) {
    // the cards don't all fit → projects hold the 3-row minimum; the CARDS section scrolls
    rail.classList.add("rail-snap");
    a.sec.style.height = cards.secH(kC) + "px";
    b.sec.style.height = hRmin + "px";
    return;
  }
  // ALL cards fit → the leftover goes back to projects (whole rows only, may exceed 3)
  const hC = cards.secH(cards.n);
  let kR = rows.maxK(H - hC);
  if (rows.n && kR < MIN_ROWS && hC + hRmin <= H) kR = MIN_ROWS; // keep the 3-row floor when it fits
  if (rows.n && kR < 1) kR = 1; // at least one whole row when there is one
  rail.classList.add("rail-snap");
  a.sec.style.height = hC + "px";
  b.sec.style.height = rows.secH(kR) + "px";
}

/* ── pinned mutual-swarm top row (mockup C, iteration 3) ─────────────────
   A strip pinned to the TOP of the canvas (always visible, never scrolls
   away), rendered at the board's zoom (scales with the board), with a
   horizontal scrollbar when the row overfills the visible width. Bucket
   order = data order → new buckets auto-place left→right. Buckets keep a
   virtual world slot (y=40) for fit/minimap fallbacks.
   it.8 — SCALE CAP (user: "46% zoom looks best"): the row scales with the
   board zoom but MUST NOT grow beyond its 46%-zoom size — above that the
   board zooms freely while the strip holds its size (less blocking). */
const MUT_PAD = 12, MUT_GAP = 16;
const STRIP_MAX_Z = 0.46;                    // it.8 — the strip's scale ceiling
const stripZ = () => Math.min(S.view.z, STRIP_MAX_Z);
function layoutMutrow() {
  const row = $("#mutrow");
  if (!row) return;
  const inner = $("#mutrow-inner");
  const pins = S.data.projects[S.board].filter((p) => p.kind === "mutual" && p._el && p._el.parentNode === inner);
  if (!pins.length) { row.hidden = true; return; }
  row.hidden = false;
  if (S.focused) { row.classList.add("strip-hidden"); return; }   // it.5 — focus view: strip hidden (too cluttered)
  row.classList.remove("strip-hidden");
  const z = stripZ(); // it.8 — capped scale: min(board zoom, 46%)
  let x = MUT_PAD;
  for (const p of pins) {
    p._stripX = x;
    p._el.style.left = x + "px";
    p._el.style.top = MUT_PAD + "px";
    x += p.w + MUT_GAP;
  }
  const contentW = x - MUT_GAP + MUT_PAD;
  const contentH = Math.max(...pins.map((p) => p.h)) + MUT_PAD * 2;
  inner.style.width = (contentW * z) + "px";   // layout size follows zoom → native scrollbar
  inner.style.height = (contentH * z) + "px";
  inner.style.transform = `scale(${z})`;
}

/* ── viewport (pan/zoom) ─────────────────────────────────────────────────── */
function applyView() {
  S.world.style.transform = `translate(${S.view.x}px, ${S.view.y}px) scale(${S.view.z})`;
  const lab = $("#zoomlab");
  if (lab) lab.textContent = Math.round(S.view.z * 100) + "%";
  const cs = $("#canvas");
  if (cs) { const s = Math.max(8, Math.round(24 * S.view.z)); cs.style.backgroundSize = s + "px " + s + "px"; }
  layoutMutrow();   // strip row scales with the board zoom
  updateWires();    // strip-anchored shared wires follow the live view
  if (S.cfg.minimap) drawMinimap();
}
function zoomAt(cx, cy, factor) {
  const r = $("#canvas").getBoundingClientRect();
  const px = cx - r.left, py = cy - r.top;
  const z0 = S.view.z;
  const z1 = Math.min(2.5, Math.max(0.25, z0 * factor));
  const k = z1 / z0;
  S.view.x = px - (px - S.view.x) * k;
  S.view.y = py - (py - S.view.y) * k;
  S.view.z = z1;
  applyView();
}
/* world-space height of the pinned strip band (0 when hidden). The strip scales
   with the board zoom but is CAPPED at 46% (it.8) — screen height = k·min(z, 0.46) —
   so fit/frame must place content in the region BELOW that band (otherwise the
   pinned row occludes framed content; user-reported: rail-click hid 213–326px). */
function stripWorldH() {
  const inner = $("#mutrow-inner");
  if (!inner || !S.cfg.bucketsTop || S.board !== "active") return 0;
  if (S.focused) return 0; // it.5 — strip hidden in focus view → full canvas is usable
  const pins = S.data.projects[S.board].filter((p) => p.kind === "mutual" && p._el && p._el.parentNode === inner);
  if (!pins.length) return 0;
  return Math.max(...pins.map((p) => p.h)) + 2 * MUT_PAD;
}
function fitView(animate = true) {
  const list = S.data.projects[S.board];
  if (!list.length) return;
  /* strip-pinned buckets render in the reserved top band — their data slots are
     phantom, so exclude them from the fitted bounds (for A/B, where they are
     ordinary world groups, inStrip is false and this changes nothing) */
  const inStrip = (p) => !!$("#mutrow-inner") && S.cfg.bucketsTop && S.board === "active" && p.kind === "mutual";
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  for (const p of list) {
    if (inStrip(p)) continue;
    x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y);
    x1 = Math.max(x1, p.x + p.w); y1 = Math.max(y1, p.y + p.h);
  }
  if (x0 === 1e9) return;
  const r = $("#canvas").getBoundingClientRect();
  const pad = 48;
  const k0 = stripWorldH(); // strip world height (unscaled)
  const bandAt = (z) => k0 * Math.min(z, STRIP_MAX_Z); // it.8 — strip band in SCREEN px (capped)
  const cap = r.height - pad * 2;
  // vertical max-z (need(z) = (y1−y0)·z + bandAt(z) ≤ cap, monotonic in z):
  let zVert;
  if ((y1 - y0) * STRIP_MAX_Z + bandAt(STRIP_MAX_Z) <= cap) zVert = (cap - bandAt(STRIP_MAX_Z)) / (y1 - y0); // z above the cap
  else zVert = cap / (y1 - y0 + k0); // z below the cap (band still = k0·z there)
  const z = Math.min(2, Math.max(0.25, Math.min((r.width - pad * 2) / (x1 - x0), zVert)));
  const vx = (r.width - (x1 - x0) * z) / 2 - x0 * z;
  const band = bandAt(z);
  const vy = band + (r.height - band - (y1 - y0) * z) / 2 - y0 * z; // center in the region BELOW the strip
  if (!animate) { S.view = { x: vx, y: vy, z }; applyView(); return; }
  const from = { ...S.view }, t0 = performance.now(), dur = 260;
  const step = (t) => {
    const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
    S.view = { x: from.x + (vx - from.x) * e, y: from.y + (vy - from.y) * e, z: from.z + (z - from.z) * e };
    applyView();
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
function frameItems(pids) {
  const ps = pids.map(findProject).filter((p) => p && p._el);
  if (!ps.length) return;
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  for (const p of ps) { x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y); x1 = Math.max(x1, p.x + p.w); y1 = Math.max(y1, p.y + p.h); }
  const r = $("#canvas").getBoundingClientRect();
  const k0 = stripWorldH(); // strip world height; screen band = k0·min(z, 0.46) (it.8 cap)
  const z = Math.min(1.6, Math.max(0.3, Math.min(r.width / (x1 - x0 + 120), r.height / (y1 - y0 + 120 + k0))));
  S.view.z = z;
  S.view.x = (r.width - (x1 - x0) * z) / 2 - x0 * z;
  const band = k0 * Math.min(z, STRIP_MAX_Z); // true screen band (conservative fit above)
  S.view.y = band + (r.height - band - (y1 - y0) * z) / 2 - y0 * z;
  applyView();
}

/* ── focus view (mockup C, iteration 5) ────────────────────────────────────
   Rail click = FOCUS a project: the mutual-swarm strip is HIDDEN (too
   cluttered at focus zoom — user rule it.5) and the project frames in the
   full canvas. Closing (Esc · click empty canvas · re-click the rail row)
   restores the whole-board view + strip — same idiom as the live swarm
   ("click the bubble, Esc, or empty canvas to close", SwarmView.tsx:1449). */
function setFocus(pid) {
  if (S.focused === pid) return;
  S.focused = pid;
  const row = $("#mutrow");
  if (row) row.classList.add("strip-hidden");
  const hint = $("#focushint");
  if (hint) {
    const p = findProject(pid);
    if (p) hint.querySelector(".fh-name").textContent = p.name;
    hint.hidden = false;
  }
  layoutMutrow();
  updateWires();
}
function closeFocus() {
  if (!S.focused) return;
  S.focused = null;
  const row = $("#mutrow");
  if (row) row.classList.remove("strip-hidden");
  const hint = $("#focushint");
  if (hint) hint.hidden = true;
  layoutMutrow();
  updateWires();
  fitView(true); // back to the whole board (live: closing "restores the exact prior view")
}

/* ── minimap ─────────────────────────────────────────────────────────────── */
function drawMinimap() {
  const mm = $("#minimap");
  if (!mm) return;
  const cv = mm.querySelector("canvas");
  const W = 170, H = 108, dpr = devicePixelRatio || 1;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  const list = S.data.projects[S.board];
  if (!list.length) return;
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  for (const p of list) { x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y); x1 = Math.max(x1, p.x + p.w); y1 = Math.max(y1, p.y + p.h); }
  x0 -= 40; y0 -= 40; x1 += 40; y1 += 40;
  const s = Math.min(W / (x1 - x0), H / (y1 - y0));
  const ox = (W - (x1 - x0) * s) / 2, oy = (H - (y1 - y0) * s) / 2;
  for (const p of list) {
    const boardTheme = S.cfg.theme === "board";
    g.fillStyle = projectIsLive(p) ? "rgba(34,211,238,.55)" : boardTheme ? (p.kind === "mutual" ? "#7c6ba8" : "#52525b") : p.color;
    g.globalAlpha = p.kind === "mutual" ? 0.5 : 0.75;
    g.fillRect(ox + (p.x - x0) * s, oy + (p.y - y0) * s, Math.max(3, p.w * s), Math.max(3, p.h * s));
  }
  g.globalAlpha = 1;
  // viewport rect
  const r = $("#canvas").getBoundingClientRect();
  const vx = (-S.view.x) / S.view.z, vy = (-S.view.y) / S.view.z;
  const vw = r.width / S.view.z, vh = r.height / S.view.z;
  g.strokeStyle = S.cfg.theme === "board" ? "#67e8f9" : "#aaf"; g.lineWidth = 1;
  g.strokeRect(ox + (vx - x0) * s, oy + (vy - y0) * s, vw * s, vh * s);
  mm.dataset.map = JSON.stringify({ x0, y0, x1, y1, s, ox, oy });
}
function minimapJump(cx, cy) {
  const mm = $("#minimap");
  const m = JSON.parse(mm.dataset.map || "null");
  if (!m) return;
  const r = mm.getBoundingClientRect();
  const wx = (cx - r.left - m.ox) / m.s + m.x0;
  const wy = (cy - r.top - m.oy) / m.s + m.y0;
  const cr = $("#canvas").getBoundingClientRect();
  S.view.x = cr.width / 2 - wx * S.view.z;
  S.view.y = cr.height / 2 - wy * S.view.z;
  applyView();
}

/* ── selection + search ──────────────────────────────────────────────────── */
function clearSelection() {
  $$(".node.selected").forEach((n) => n.classList.remove("selected"));
  S.selected = null;
  setSelProject(null); /* it.14 — the selection glow clears with Esc / empty canvas (live: “click the bubble, Esc, or empty canvas to close”) */
}
/* it.14 — single source of truth for “which project is selected / in focus” (S.selProject).
   Drives: the rail row .sel (left menu), the canvas group .sel (soft cyan glow —
   hover-glow geometry, core.css .group.board.sel .g-skin), and the inspector
   contents + pinned actions bar. null = nothing selected. render() re-applies it
   after groups/rows are recreated, so the glow survives re-renders. */
function setSelProject(pid) {
  if (!S) return;
  S.selProject = pid;
  for (const p of S.data.projects[S.board] || []) if (p._el) p._el.classList.toggle("sel", p.id === pid);
  $$("#rail .r-proj").forEach((r) => r.classList.toggle("sel", r.dataset.pid === pid));
  const a = $("#inspector #i-actions");
  if (a) a.hidden = (pid == null); /* it.14 — no selection → the actions bar hides (inspectorProject/inspectorEmpty re-assert on content change) */
}
function applySearch() {
  const q = (S.search || "").toLowerCase();
  if (!q) { $$(".node.dim, .group.dim").forEach((e) => e.classList.remove("dim")); return; }
  for (const p of S.data.projects[S.board]) {
    const match = p.name.toLowerCase().includes(q) || p.jobs.some((j) => j.task.toLowerCase().includes(q));
    if (p._el) p._el.classList.toggle("dim", !match);
    if (p._el) $$(".node", p._el).forEach((n) => {
      const j = findJob(n.dataset.job);
      n.classList.toggle("dim", !(match && j && j.task.toLowerCase().includes(q)));
    });
  }
}

/* ── dock / rail drag-assign (rule 1: unsorted → assign) ────────────────── */
function startDockDrag(e, jobId) {
  const job = findJob(jobId);
  if (!job) return;
  e.preventDefault();
  const src = e.currentTarget;
  const ghost = $("#ghost");
  ghost.innerHTML = "";
  const n = renderNode(job, {});
  n.style.position = "static"; n.style.boxShadow = "none";
  ghost.appendChild(n);
  ghost.style.display = "block";
  moveGhost(e);
  src && src.classList.add("dragging");
  const move = (ev) => moveGhost(ev);
  const up = (ev) => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    ghost.style.display = "none";
    ghost.innerHTML = ""; // keep the DOM clean (no stray nodes outside groups)
    src && src.classList.remove("dragging");
    dropJob(ev, job);
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
}
/* pinned strip bucket under the cursor (mockup C, iteration 3) */
function stripBucketAt(cx, cy) {
  const row = $("#mutrow");
  if (!row || row.hidden) return null;
  const el = document.elementFromPoint(cx, cy);
  const g = el && el.closest && el.closest("#mutrow .group");
  return g ? findProject(g.dataset.project) : null;
}
function moveGhost(e) {
  const g = $("#ghost");
  g.style.left = e.clientX + 12 + "px";
  g.style.top = e.clientY - 20 + "px";
  // highlight drop target
  $$(".group").forEach((el) => el.classList.remove("dropok"));
  $$(".r-proj").forEach((el) => el.classList.remove("dropok"));
  const rp = railProjectAt(e.clientX, e.clientY);
  if (rp && !rp.locked) {
    const el = $$(".r-proj").find((x) => x.querySelector(".nm") && x.querySelector(".nm").textContent === rp.name);
    if (el) el.classList.add("dropok");
    return;
  }
  const t = stripBucketAt(e.clientX, e.clientY) || groupAtPoint(e.clientX, e.clientY);
  if (t && !t.locked) t._el.classList.add("dropok");
}
function groupAtPoint(cx, cy) {
  const r = $("#canvas").getBoundingClientRect();
  const wx = (cx - r.left - S.view.x) / S.view.z;
  const wy = (cy - r.top - S.view.y) / S.view.z;
  for (const p of S.data.projects[S.board]) {
    if (p.x <= wx && wx <= p.x + p.w && p.y <= wy && wy <= p.y + p.h) return p;
  }
  return null;
}
/* drop target in the left rail's PROJECT LIST (mockup C) — element under the cursor */
function railProjectAt(cx, cy) {
  const el = document.elementFromPoint(cx, cy);
  const rp = el && el.closest && el.closest(".r-proj");
  if (!rp) return null;
  const nm = rp.querySelector(".nm");
  return nm ? findProject(nm.textContent) : null;
}
/* ── live board-state actions (web build) — confirm popover → bridge → refresh.
   Same guardrails + UNDO semantics as the live circle surface (SwarmView.tsx). */
function liveDeliver(p) {
  const b = BR();
  if (b.readOnly) return toast(READONLY_MSG);
  const el = openPop(`
    <h4>✓ mark “${esc(p.name)}” as delivered?</h4>
    <div class="hint">Delivered is <b>locked, read-only</b> (reports + details only). Shared bucket jobs are copied in; originals stay in their buckets. Undo = restore (a reason is recorded).</div>
    <div class="acts">
      <button class="btn" id="ldcancel">Cancel</button>
      <button class="btn primary" id="ldgo">✓ mark delivered</button>
    </div>`, 80, 120);
  $("#ldcancel", el).onclick = closePopovers;
  $("#ldgo", el).onclick = () => {
    closePopovers();
    b.deliver(p.name).then(() => b.refresh())
      .then(() => toast(`“${esc(p.name)}” delivered — on the Delivered swarms board`, {
        undo: () => b.restore(p.name, "undone from the swarm grid").then(() => b.refresh()).catch(UNDO_FAIL),
      }))
      .catch((e) => toast(LIVE_ERR(e)));
  };
}
function liveArchive(p) {
  const b = BR();
  if (b.readOnly) return toast(READONLY_MSG);
  const el = openPop(`
    <h4>🗄 archive “${esc(p.name)}”?</h4>
    <div class="hint">It moves to the <b>Archived swarms</b> board. Jobs stay filed; goal, history, members and reports are preserved. Undo = unarchive.</div>
    <div class="acts">
      <button class="btn" id="larcancel">Cancel</button>
      <button class="btn primary" id="largow">🗄 archive</button>
    </div>`, 80, 120);
  $("#larcancel", el).onclick = closePopovers;
  $("#largow", el).onclick = () => {
    closePopovers();
    b.archive(p.name).then(() => b.refresh())
      .then(() => toast(`“${esc(p.name)}” archived — on the Archived swarms board`, {
        undo: () => b.unarchive(p.name).then(() => b.refresh()).catch(UNDO_FAIL),
      }))
      .catch((e) => toast(LIVE_ERR(e)));
  };
}
function liveMerge(p, cx, cy) {
  const b = BR();
  if (b.readOnly) return toast(READONLY_MSG);
  const targets = (S.data.projects.active || []).filter((x) => x.name !== p.name && x.kind === p.kind && !x.locked);
  if (!targets.length)
    return toast(p.kind === "mutual" ? "no other mutual-swarm on the Active board (mutual → mutual only)" : "no other project on the Active board to merge into");
  const rows = targets.map((t) => `<div class="mem" data-nm="${esc(t.name)}" style="cursor:pointer"><span class="who">${esc(t.name)}</span><span class="role">${esc(t.kind)}</span></div>`).join("");
  const el = openPop(`
    <h4>🔀 merge “${esc(p.name)}” into…</h4>
    <div class="hint">The source is archived with a <b>merged-into</b> record (fully undoable — unarchive). Jobs stay filed; shared links re-point to the target.</div>
    <div class="mems" style="max-height:220px;overflow:auto">${rows}</div>
    <div class="acts"><button class="btn" id="lmcancel">Cancel</button></div>`, cx, cy);
  $$(".mem", el).forEach((m) => {
    m.onclick = () => {
      const nm = m.dataset.nm;
      closePopovers();
      b.merge(p.name, nm).then(() => b.refresh())
        .then(() => toast(`merged “${esc(p.name)}” → “${esc(nm)}”`, {
          undo: () => b.unarchive(p.name).then(() => b.refresh()).catch(UNDO_FAIL),
        }))
        .catch((e) => toast(LIVE_ERR(e)));
    };
  });
  $("#lmcancel", el).onclick = closePopovers;
}
function liveDelete(p) {
  const b = BR();
  if (b.readOnly) return toast(READONLY_MSG);
  const el = openPop(`
    <h4>🗑 permanently delete “${esc(p.name)}”?</h4>
    <div class="hint">⚠ <b>THIS CANNOT BE UNDONE.</b> The project + its records are removed; the job cards it holds are returned to the unsorted tray (the work is kept); shared links pointing at it are removed.</div>
    <div class="acts">
      <button class="btn" id="ldelcancel">Cancel</button>
      <button class="btn" id="ldelgo" style="color:#f87171">yes — permanently delete</button>
    </div>`, 80, 120);
  $("#ldelcancel", el).onclick = closePopovers;
  $("#ldelgo", el).onclick = () => {
    closePopovers();
    b.deleteProject(p.name).then(() => b.refresh())
      .then(() => toast(`“${esc(p.name)}” permanently deleted from Dokkaebi`))
      .catch((e) => toast(LIVE_ERR(e)));
  };
}
/* ── live re-file (web build) — mirrors SwarmView.onDropJob semantics ──────
   tray → project/bucket = move · bucket job → project = share-or-move prompt
   (share = link, move = re-home + break links) · shared-in job → its own bucket
   = un-share the source project · project job → bucket = re-home. */
function liveRefi(job, t, ev, fromPid) {
  const b = BR();
  if (b.readOnly) return toast(READONLY_MSG);
  const homeP = homeOf(job);
  const prevName = homeP ? homeP.name : "";
  if (t.kind === "mutual") {
    if (job.home === t.id) {
      if (fromPid) {
        b.unlink(job.id, fromPid).then(() => b.refresh())
          .then(() => toast(`un-shared from “${esc(fromPid)}” — job stays in the bucket`, {
            undo: () => b.link(job.id, fromPid).then(() => b.refresh()).catch(UNDO_FAIL),
          }))
          .catch((e) => toast(LIVE_ERR(e)));
      } else toast("already in this bucket — nothing changed");
      return;
    }
    b.move(job.id, t.name).then(() => b.refresh())
      .then(() => toast(`“${esc(job.task.slice(0, 34))}” ⇌ bucketed in “${esc(t.name)}”`, {
        undo: () => b.move(job.id, prevName).then(() => b.refresh()).catch(UNDO_FAIL),
      }))
      .catch((e) => toast(LIVE_ERR(e)));
    return;
  }
  if (job.home === t.id) { toast("already in this project — nothing changed"); return; }
  if (homeP && homeP.kind === "mutual") {
    const el = openPop(`
      <h4>⇌ share or move?</h4>
      <div class="hint">“${esc(job.task)}” lives in bucket <b>“${esc(homeP.name)}”</b>.
      <b>Share</b> keeps it in the bucket and links it to “${esc(t.name)}” (existing links stay intact).
      <b>Move</b> re-homes it to “${esc(t.name)}”${(job.sharedWith || []).length ? " — <b>breaks its " + job.sharedWith.length + " shared link(s)</b>" : ""}.</div>
      <div class="acts">
        <button class="btn" id="mvmv">⚠ move</button>
        <button class="btn primary" id="mvsh">⇌ share</button>
      </div>`, ev.clientX, ev.clientY);
    $("#mvsh", el).onclick = () => {
      closePopovers();
      b.link(job.id, t.name).then(() => b.refresh())
        .then(() => toast(`⇌ shared with “${esc(t.name)}” — stays in the bucket`, {
          undo: () => b.unlink(job.id, t.name).then(() => b.refresh()).catch(UNDO_FAIL),
        }))
        .catch((e) => toast(LIVE_ERR(e)));
    };
    $("#mvmv", el).onclick = () => {
      closePopovers();
      b.move(job.id, t.name).then(() => b.refresh())
        .then(() => toast(`moved to “${esc(t.name)}” — left the bucket (links broken)`, {
          undo: () => b.move(job.id, homeP.name).then(() => b.refresh()).catch(UNDO_FAIL),
        }))
        .catch((e) => toast(LIVE_ERR(e)));
    };
    return;
  }
  b.move(job.id, t.name).then(() => b.refresh())
    .then(() => toast(`filed into “${esc(t.name)}”`, {
      undo: () => b.move(job.id, prevName).then(() => b.refresh()).catch(UNDO_FAIL),
    }))
    .catch((e) => toast(LIVE_ERR(e)));
}

/* ── re-file a job to a target group (shared by dock-drop AND node-drag) ───── */
function refileJob(job, t, ev, fromPid) {
  if (t.locked) { toast(`🔒 “${esc(t.name)}” is delivered — locked, human-only re-open`); return; }
  if (BR()) { liveRefi(job, t, ev, fromPid); return; }
  const prevHome = job.home, prevSw = [...(job.sharedWith || [])];
  const removeEverywhere = () => {
    for (const list of Object.values(S.data.projects))
      for (const p of list) p.jobs = p.jobs.filter((j) => j.id !== job.id);
    S.data.unsorted = S.data.unsorted.filter((j) => j.id !== job.id);
  };
  const restore = () => {
    removeEverywhere();
    job.home = prevHome; job.sharedWith = prevSw;
    if (prevHome) findProject(prevHome).jobs.push(job);
    else S.data.unsorted.push(job);
    render();
  };
  const homeP = homeOf(job);
  if (t.kind === "mutual" && homeP && homeP.kind === "project") {
    // project → bucket: move back (un-share)
    removeEverywhere();
    t.jobs.push(job); job.home = t.id; job.sharedWith = [];
    render();
    toast(`“${esc(job.task.slice(0, 34))}…” → back into bucket “${esc(t.name)}” (un-shared)`, { undo: restore });
    return;
  }
  if (t.kind === "mutual") {
    removeEverywhere();
    t.jobs.push(job); job.home = t.id; job.sharedWith = [];
    render();
    toast(`filed into bucket “${esc(t.name)}”`, { undo: restore });
    return;
  }
  // project target
  if (homeP && homeP.kind === "mutual" && !job.sharedWith.includes(t.id)) {
    // share-or-move prompt (v2 semantics: share keeps bucket home + link; move breaks links)
    const el = openPop(`
      <h4>⇌ share or move?</h4>
      <div class="hint">“${esc(job.task)}” lives in bucket <b>“${esc(homeP.name)}”</b>.
      <b>Share</b> keeps it in the bucket and links it to “${esc(t.name)}” (existing links stay intact).
      <b>Move</b> re-homes it to “${esc(t.name)}”${(job.sharedWith || []).length ? " — <b>breaks its " + job.sharedWith.length + " shared link(s)</b>" : ""}.</div>
      <div class="acts">
        <button class="btn" id="mvmv">⚠ move</button>
        <button class="btn primary" id="mvsh">⇌ share</button>
      </div>`, ev.clientX, ev.clientY);
    $("#mvsh", el).onclick = () => {
      job.sharedWith = [...new Set([...(job.sharedWith || []), t.id])];
      closePopovers(); render();
      toast(`⇌ shared with “${esc(t.name)}” — stays in the bucket`, { undo: () => { job.sharedWith = prevSw; render(); } });
    };
    $("#mvmv", el).onclick = () => {
      removeEverywhere();
      t.jobs.push(job); job.home = t.id; job.sharedWith = [];
      closePopovers(); render();
      toast(`moved to “${esc(t.name)}” — left the bucket (links broken)`, { undo: restore });
    };
    return;
  }
  // plain (re)file
  removeEverywhere();
  t.jobs.push(job); job.home = t.id;
  render();
  toast(`filed into “${esc(t.name)}”`, { undo: restore });
}

function dropJob(e, job) {
  /* canvas group OR the pinned bucket strip OR the left rail's project list (mockup C) */
  const t = stripBucketAt(e.clientX, e.clientY) || groupAtPoint(e.clientX, e.clientY) || railProjectAt(e.clientX, e.clientY);
  if (!t) {
    /* iteration 4: drop on EMPTY board space (no project highlighted) → prompt to
       create a project there and file the card into it (C only, via cfg.promptCreate) */
    const cr = $("#canvas").getBoundingClientRect();
    const onBoard = e.clientX >= cr.left && e.clientX <= cr.right && e.clientY >= cr.top && e.clientY <= cr.bottom;
    if (S.cfg.promptCreate && onBoard) {
      /* iteration 4b: the ⇌ strip is the mutual-swarm domain — an off-bucket drop
         there prompts for a BUCKET (next left→right slot), not a project */
      if (stripRowAt(e.clientX, e.clientY)) return promptCreateBucket(e, job);
      return promptCreateWithJob(e, job);
    }
    toast("drop on a <b>project</b>, a <b>bucket ⇌</b>, or the <b>left list</b> to file it");
    return;
  }
  refileJob(job, t, e);
}

/* ── iteration 4 — empty-board drop → “create a project?” prompt ────────────
   Same popover mechanism + v2 goal rule as createProjectAt, but the created
   project immediately receives the dropped card. UNDO removes the brand-new
   project and returns the card to the unsorted tray. */
function promptCreateWithJob(e, job) {
  const r = $("#canvas").getBoundingClientRect();
  const wx = (e.clientX - r.left - S.view.x) / S.view.z - 260;
  const wy = (e.clientY - r.top - S.view.y) / S.view.z - 40;
  const el = openPop(`
    <h4>＋ No project here — create one?</h4>
    <div class="hint">Dropped on empty board space. Create a project here and file <b>“${esc(job.task)}”</b> into it as its first job.</div>
    <div class="row"><input id="cpname" type="text" placeholder="name…" value="New project" /></div>
    <div class="hint">Goal (endstate) — required for projects, append-only history.</div>
    <div class="row"><input id="cpgoal" type="text" placeholder="goal…" /></div>
    <div class="acts">
      <button class="btn" id="cpcancel">Cancel</button>
      <button class="btn primary" id="cpcreate">Create + file card</button>
    </div>`, e.clientX, e.clientY);
  $("#cpcancel", el).onclick = closePopovers;
  $("#cpcreate", el).onclick = () => {
    const name = $("#cpname", el).value.trim() || "New project";
    const goal = $("#cpgoal", el).value.trim();
    if (!goal) return toast("goal is required for new projects (v2 rule)");
    if (BR()) {
      const b = BR();
      if (b.readOnly) return toast(READONLY_MSG);
      closePopovers();
      b.createProject({ name, kind: "project", goal })
        .then(() => b.move(job.id, name))
        .then(() => b.refresh())
        .then(() => toast(`created “${esc(name)}” + filed “${esc(job.task.slice(0, 30))}”`, {
          undo: () => b.deleteProject(name).then(() => b.refresh()).catch(UNDO_FAIL),
        }))
        .catch((e) => toast(LIVE_ERR(e)));
      return;
    }
    const p = {
      id: "p-" + Math.random().toString(36).slice(2, 8), name, kind: "project", goal,
      color: "#5a8ac2", x: Math.max(20, wx), y: Math.max(20, wy), w: 520, h: 250,
      members: [{ u: "bionic", r: "owner" }], jobs: [], sort: "updated",
    };
    S.data.projects.active.push(p);
    S.data.unsorted = S.data.unsorted.filter((j) => j.id !== job.id);
    job.home = p.id; job.sharedWith = [];
    p.jobs.push(job);
    closePopovers(); render();
    toast(`created “${esc(name)}” + filed “${esc(job.task.slice(0, 30))}…”`, {
      undo: () => {
        S.data.projects.active = S.data.projects.active.filter((q) => q.id !== p.id);
        job.home = null; job.sharedWith = [];
        S.data.unsorted.push(job);
        render();
      },
    });
  };
}

/* strip row under the cursor but NOT over a bucket (iteration 4b) */
function stripRowAt(cx, cy) {
  const row = $("#mutrow");
  if (!row || row.hidden) return false;
  const r = row.getBoundingClientRect();
  return cx >= r.left && cx <= r.right && cy >= r.top && cy <= r.bottom;
}

/* ── iteration 4b — ⇌-strip drop (off bucket) → “create a mutual-swarm?” prompt
   Buckets have no goal (by design, v2 rule). The new bucket takes the next strip
   slot (left→right, same as the ＋ / dbl-click create) and receives the dropped
   card. UNDO removes the bucket and returns the card to the unsorted tray. */
function promptCreateBucket(e, job) {
  const el = openPop(`
    <h4>⇌ No bucket here — create a mutual-swarm?</h4>
    <div class="hint">Dropped on the mutual-swarm strip. Create a new bucket ⇌ (no goal — by design) and file <b>“${esc(job.task)}”</b> into it. It takes the next strip slot (left→right).</div>
    <div class="row"><input id="cbname" type="text" placeholder="name…" value="New mutual-swarm" /></div>
    <div class="acts">
      <button class="btn" id="cbcancel">Cancel</button>
      <button class="btn primary" id="cbcreate">Create + file card</button>
    </div>`, e.clientX, e.clientY);
  $("#cbcancel", el).onclick = closePopovers;
  $("#cbcreate", el).onclick = () => {
    const name = $("#cbname", el).value.trim() || "New mutual-swarm";
    if (BR()) {
      const b = BR();
      if (b.readOnly) return toast(READONLY_MSG);
      closePopovers();
      b.createProject({ name, kind: "mutual", goal: null })
        .then(() => b.move(job.id, name))
        .then(() => b.refresh())
        .then(() => {
          const scr = $("#mutrow-scroll");
          if (scr && scr.scrollWidth > scr.clientWidth) scr.scrollLeft = scr.scrollWidth; // reveal the new rightmost bucket
          toast(`created bucket ⇌ “${esc(name)}” + filed “${esc(job.task.slice(0, 30))}”`, {
            undo: () => b.deleteProject(name).then(() => b.refresh()).catch(UNDO_FAIL),
          });
        })
        .catch((e) => toast(LIVE_ERR(e)));
      return;
    }
    const p = {
      id: "b-" + Math.random().toString(36).slice(2, 8), name, kind: "mutual", goal: null,
      color: "#7c5cbf", x: 40, y: 40, w: 520, h: 250,
      members: [{ u: "bionic", r: "owner" }], jobs: [], sort: "updated",
    };
    S.data.projects.active.push(p);
    S.data.unsorted = S.data.unsorted.filter((j) => j.id !== job.id);
    job.home = p.id; job.sharedWith = [];
    p.jobs.push(job);
    closePopovers(); render();
    const scr = $("#mutrow-scroll");
    if (scr && scr.scrollWidth > scr.clientWidth) scr.scrollLeft = scr.scrollWidth; // reveal the new rightmost bucket
    toast(`created bucket ⇌ “${esc(name)}” + filed “${esc(job.task.slice(0, 30))}…”`, {
      undo: () => {
        S.data.projects.active = S.data.projects.active.filter((q) => q.id !== p.id);
        job.home = null; job.sharedWith = [];
        S.data.unsorted.push(job);
        render();
      },
    });
  };
}

/* ── node drag (within/across groups) ────────────────────────────────────── */
function nodeDrag(e, el, job) {
  if (e.button !== 0) return;
  e.stopPropagation(); e.preventDefault();
  const g0 = el.closest(".group");
  const parent = el.parentElement;
  const r0 = parent.getBoundingClientRect();
  const elW = el.offsetWidth, elH = el.offsetHeight;
  let x0 = el.offsetLeft, y0 = el.offsetTop;
  const start = { x: e.clientX, y: e.clientY };
  const move = (ev) => {
    if (Math.abs(ev.clientX - start.x) + Math.abs(ev.clientY - start.y) > 4) S._nodeDragMoved = true; // live: a real drag (suppress click-open on release)
    const dx = (ev.clientX - start.x) / S.view.z, dy = (ev.clientY - start.y) / S.view.z;
    el.style.left = Math.max(-40, x0 + dx) + "px";
    el.style.top = Math.max(0, y0 + dy) + "px";
    updateWires();
  };
  const up = (ev) => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    const t = groupAtPoint(ev.clientX, ev.clientY);
    if (t && t._el !== g0) refileJob(job, t, ev, g0 ? g0.dataset.project : null); // bucket↔project semantics included (share-or-move)
    else if (t && t._el === g0) {
      // stayed: persist free position (graph mode) — store as job._fx/_fy
      job._fx = el.offsetLeft; job._fy = el.offsetTop;
    }
    render();
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
}

/* ── group drag + resize ─────────────────────────────────────────────────── */
function groupDrag(e, p) {
  if (e.button !== 0) return;
  if (e.target.closest(".gbtn, .gsort, .node, .g-resize")) return;
  e.preventDefault();
  const start = { x: e.clientX, y: e.clientY }, x0 = p.x, y0 = p.y;
  const el = p._el;
  const move = (ev) => {
    p.x = x0 + (ev.clientX - start.x) / S.view.z;
    p.y = y0 + (ev.clientY - start.y) / S.view.z;
    el.style.left = p.x + "px"; el.style.top = p.y + "px";
    updateWires();
  };
  const up = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    if (S.cfg.minimap) drawMinimap();
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
}
function groupResize(e, p) {
  e.stopPropagation(); e.preventDefault();
  const start = { x: e.clientX, y: e.clientY }, w0 = p.w, h0 = p.h;
  const el = p._el;
  const move = (ev) => {
    p.w = Math.max(300, w0 + (ev.clientX - start.x) / S.view.z);
    p.h = Math.max(150, h0 + (ev.clientY - start.y) / S.view.z);
    el.style.width = p.w + "px"; el.style.height = p.h + "px";
    if (S.cfg.grid) layoutGroup(p, true);
  };
  const up = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    render();
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
}

/* ── tidy up (ComfyUI TidyUpButton) ──────────────────────────────────────── */
function tidyUp() {
  const list = S.data.projects[S.board].filter((p) => !p.locked || true);
  const cols = Math.max(1, Math.ceil(Math.sqrt(list.length / 1.4)));
  const cw = 560, ch = 340, gx = 560, gy = 360;
  list.sort((a, b) => (a.kind === b.kind ? (a.kind === "mutual" ? 0 : a.name.localeCompare(b.name)) : a.kind === "mutual" ? 1 : -1)); // mutuals keep creation order (strip row order)
  list.forEach((p, i) => {
    const c = i % cols, r = Math.floor(i / cols);
    p.x = 48 + c * gx; p.y = 48 + r * gy;
    p.w = Math.max(520, p.w);
  });
  render();
  toast("tidied — groups in a grid, jobs sorted per group");
}

/* ── create project (dblclick / dock button) ────────────────────────────── */
function createProjectAt(cx, cy) {
  const r = $("#canvas").getBoundingClientRect();
  const wx = (cx - r.left - S.view.x) / S.view.z - 260;
  const wy = (cy - r.top - S.view.y) / S.view.z - 40;
  const el = openPop(`
    <h4>＋ New project</h4>
    <div class="row"><input id="npname" type="text" placeholder="name…" value="New project" /></div>
    <div class="row">
      <select id="npkind" style="flex:1;background:var(--bg-panel-3);border:1px solid #444;color:var(--fg);border-radius:5px;padding:5px 8px;font-size:12.5px">
        <option value="project">project (goal required)</option>
        <option value="mutual">mutual-swarm ⇌ bucket (no goal)</option>
      </select>
    </div>
    <div class="hint" id="npgoalwrap">Goal (endstate) — required for projects, append-only history.</div>
    <div class="row hidden" id="npgoalrow"><input id="npgoal" type="text" placeholder="goal…" /></div>
    <div class="acts">
      <button class="btn" id="npcancel">Cancel</button>
      <button class="btn primary" id="npcreate">Create</button>
    </div>`, cx, cy);
  const kindSel = $("#npkind", el);
  const sync = () => { const isProj = kindSel.value === "project";
    $("#npgoalwrap", el).classList.toggle("hidden", !isProj);
    $("#npgoalrow", el).classList.toggle("hidden", !isProj); };
  kindSel.onchange = sync; sync();
  $("#npcancel", el).onclick = closePopovers;
  $("#npcreate", el).onclick = () => {
    const name = $("#npname", el).value.trim() || "New project";
    const kind = kindSel.value;
    if (kind === "project" && !$("#npgoal", el).value.trim())
      return toast("goal is required for new projects (v2 rule)");
    if (BR()) {
      const b = BR();
      if (b.readOnly) return toast(READONLY_MSG);
      closePopovers();
      b.createProject({ name, kind, goal: kind === "project" ? $("#npgoal", el).value.trim() : null })
        .then(() => b.refresh())
        .then(() => toast(`created ${kind === "mutual" ? "bucket ⇌" : "project"} “${esc(name)}”`, {
          undo: () => b.deleteProject(name).then(() => b.refresh()).catch(UNDO_FAIL),
        }))
        .catch((e) => toast(LIVE_ERR(e)));
      return;
    }
    const p = {
      id: "p-" + Math.random().toString(36).slice(2, 8), name, kind,
      goal: kind === "project" ? $("#npgoal", el).value.trim() : null,
      color: kind === "mutual" ? "#7c5cbf" : "#5a8ac2",
      x: Math.max(20, wx), y: Math.max(20, wy), w: 520, h: 250,
      members: [{ u: "bionic", r: "owner" }], jobs: [], sort: "updated",
    };
    S.data.projects.active.push(p);
    closePopovers(); render();
    toast(`created ${kind === "mutual" ? "bucket ⇌" : "project"} “${esc(name)}”`);
  };
}

/* ── details popover (job / project) ─────────────────────────────────────── */
function jobDetails(j, x, y) {
  const home = homeOf(j);
  openPop(`
    <h4>${esc(j.task)}</h4>
    <div class="kv">
      <span class="k">status</span><span class="v">${(STATUS[j.status] || {}).label || j.status}${j.status === "active" ? " · " + Math.round((j.progress || 0) * 100) + "% (progress bar, ComfyUI LGraphNode.ts:4229)" : ""}</span>
      <span class="k">agent</span><span class="v">${esc(j.agent)} · ${esc(j.model)}</span>
      <span class="k">work type</span><span class="v">${j.workType || "—"}</span>
      <span class="k">home</span><span class="v">${home ? esc(home.name) + (home.kind === "mutual" ? " (bucket)" : "") : "unsorted tray"}</span>
      <span class="k">shared with</span><span class="v">${(j.sharedWith || []).map((id) => esc(findProject(id)?.name || id)).join(", ") || "—"}</span>
      <span class="k">tokens</span><span class="v">${fmtTok(j.tokensIn)} in → ${fmtTok(j.tokensOut)} out</span>
      <span class="k">updated</span><span class="v">${esc(j.updated)}</span>
      <span class="k">job id</span><span class="v">${j.id.slice(0, 8)}…</span>
    </div>
    <div class="hint">UI-only mock — in the app this opens the job detail surface (<code>/job/[id]</code>) with timeline, review, handoff context.</div>
    <div class="acts"><button class="btn" id="popclose">Close</button></div>`, x, y);
  $("#popclose").onclick = closePopovers;
}
function projectDetails(p, x, y) {
  const { members, sharedIn } = jobsFor(p);
  const liveN = p.jobs.filter((j) => j.status === "active" || j.status === "handoff").length;
  openPop(`
    <h4>${esc(p.name)} ${pipsHTML(p.members)}</h4>
    <div class="kv">
      <span class="k">kind</span><span class="v">${p.kind === "mutual" ? "mutual-swarm ⇌ (job bucket, no goal by design)" : "project"}</span>
      <span class="k">goal</span><span class="v">${p.goal ? esc(p.goal) : "— (required for projects)"}</span>
      <span class="k">jobs</span><span class="v">${members.length} in${sharedIn.length ? ` · ${sharedIn.length} shared-in ⇌` : ""}</span>
      <span class="k">live</span><span class="v">${liveN} active/handoff</span>
      <span class="k">members</span><span class="v">${p.members.map((m) => esc(m.u) + (m.r === "owner" ? " (owner)" : "")).join(", ")}</span>
    </div>
    <div class="acts">
      <button class="btn" id="popclose">Close</button>
      ${!p.locked ? '<button class="btn primary" id="pshare">⇄ Share…</button>' : ""}
    </div>`, x, y);
  $("#popclose").onclick = closePopovers;
  const sh = $("#pshare");
  if (sh) sh.onclick = () => shareManager(p.id, x, y);
}

/* ── context menus ───────────────────────────────────────────────────────── */
function nodeCtx(e, job) {
  e.preventDefault(); e.stopPropagation();
  const items = [
    "#JOB",
    { icon: "◉", label: "open job detail…", fn: () => { if (BR()) return BR().openJob(job.id); jobDetails(job, e.clientX, e.clientY); } },
    { icon: "⇌", label: "share / re-file… (drag to a project)", fn: () => toast("drag the node onto another project or bucket") },
    "-",
  ];
  if (!BR()) items.push({ icon: "✎", label: "rename…", fn: () => toast("mock — rename (UI only)") }); // mock-only — there is no job-rename API
  items.push({ icon: "🧺", label: "return to unsorted tray", fn: () => {
      if (BR()) {
        const b = BR();
        if (b.readOnly) return toast(READONLY_MSG);
        const homeP = homeOf(job);
        b.move(job.id, "").then(() => b.refresh())
          .then(() => toast(`“${esc(job.task.slice(0, 30))}…” → back in the unsorted tray`, {
            undo: () => (homeP ? b.move(job.id, homeP.name).then(() => b.refresh()).catch(UNDO_FAIL) : Promise.resolve()),
          }))
          .catch((e2) => toast(LIVE_ERR(e2)));
        return;
      }
      for (const list of Object.values(S.data.projects))
        for (const p of list) p.jobs = p.jobs.filter((j) => j.id !== job.id);
      job.home = null; job.sharedWith = [];
      S.data.unsorted.push(job);
      render();
      toast(`“${esc(job.task.slice(0, 30))}…” → back in the unsorted tray`);
    } });
  ctxMenu(items, e.clientX, e.clientY);
}
function groupCtx(e, p) {
  e.preventDefault(); e.stopPropagation();
  const items = [
    "#" + (p.kind === "mutual" ? "BUCKET ⇌" : "PROJECT"),
    { icon: "◉", label: "details…", fn: () => { if (BR()) return BR().openProjectDetail(p.name); projectDetails(p, e.clientX, e.clientY); } },
    { icon: "⇄", label: "share… (members)", fn: () => shareManager(p, e.clientX, e.clientY) },
    "-",
    { icon: "📄", label: "report… (detailed | ludicrous)", fn: () => { if (BR()) return BR().openProjectDetail(p.name); toast("mock — report from the lens (v2 Q7)"); } },
    { icon: "🔀", label: "merge into…", fn: () => { if (BR()) return liveMerge(p, e.clientX, e.clientY); toast("mock — merge (R1b, undoable)"); } },
    { icon: "🧹", label: "tidy jobs in this project", fn: () => { layoutGroup(p, true); render(); toast("tidied “" + esc(p.name) + "”"); } },
    "-",
    { icon: "✓", label: "mark delivered (human-only)", fn: () => { if (BR()) return liveDeliver(p); toast("mock — delivered board (locked, read-only)"); } },
    { icon: "🗄", label: "archive…", fn: () => { if (BR()) return liveArchive(p); toast("mock — archived board (undo merge / delete)"); } },
    { icon: "🗑", label: "delete… (THIS CANNOT BE UNDONE)", danger: true, fn: () => { if (BR()) return liveDelete(p); toast("mock — hard delete; job cards return to tray"); } },
  ];
  ctxMenu(items, e.clientX, e.clientY);
}
function canvasCtx(e) {
  e.preventDefault();
  ctxMenu([
    "#CANVAS",
    { icon: "＋", label: "new project…", fn: () => createProjectAt(e.clientX, e.clientY) },
    { icon: "⊡", label: "tidy up", fn: tidyUp },
    { icon: "⛶", label: "fit view", fn: () => fitView() },
    "-",
    { icon: "🔍", label: "search (top bar) / Esc to clear", fn: () => {} },
  ], e.clientX, e.clientY);
}

/* ── dock rendering (shared by A/B dock and C rail) ──────────────────────── */
function dockCard(j) {
  const el = document.createElement("div");
  if (S.cfg.theme === "board") {
    const w = wmeta(j.workType);
    el.className = "dcard board" + (j.status === "active" ? " active" : "");
    el.innerHTML = `
      <div class="d-r1"><span class="b-icon" style="color:${TONE_HEX[w.tone]}">${w.icon}</span><span class="t">${esc(j.task)}</span><span class="dot" style="background:${bdot(j.status)}"></span></div>
      <div class="d-r2"><span>${esc(j.agent || "—")}</span><span class="chip">${w.tone}</span><span>${esc(j.updated)}</span></div>`;
    el.addEventListener("pointerdown", (e) => startDockDrag(e, j.id));
    return el;
  }
  const t = TYPE[j.workType] || TYPE.custom;
  el.className = "dcard" + (j.status === "active" ? " active" : "");
  el.style.setProperty("--tb", t.bg);
  el.innerHTML = `<span class="bar"></span>
    <div class="t">${esc(j.task)}</div>
    <div class="m"><span class="dot"></span><span>${esc(j.agent || "—")}</span>
    <span class="chip">${t.name}</span><span>${esc(j.updated)}</span></div>`;
  el.addEventListener("pointerdown", (e) => startDockDrag(e, j.id));
  return el;
}
function renderDock() {
  const body = $("#dock .d-body");
  if (body) {
    body.innerHTML = "";
    for (const j of S.data.unsorted) body.appendChild(dockCard(j));
    const c = $("#dock .cnt");
    if (c) c.textContent = S.data.unsorted.length;
  }
  const rb = $("#rail .r-body.incoming");
  if (rb) {
    rb.innerHTML = "";
    for (const j of S.data.unsorted) rb.appendChild(dockCard(j));
    const c = $("#rail .inc-cnt");
    if (c) c.textContent = S.data.unsorted.length;
  }
}
function renderRailProjects() {
  const rb = $("#rail .r-body.projects");
  if (!rb) return;
  rb.innerHTML = "";
  for (const p of S.data.projects.active) {
    const el = document.createElement("div");
    el.className = "r-proj" + (p.kind === "mutual" ? " mutual" : "");
    el.dataset.pid = p.id; // it.14 — setSelProject() toggles .sel by data-pid (survives re-render)
    const live = projectIsLive(p);
    el.innerHTML = `<div class="nm">${esc(p.name)}</div>
      <div class="mt">${live ? '<span class="live" title="agent working now"></span>' : ""}
      <span>${p.jobs.length} jobs</span>${pipsHTML(p.members, 2)}</div>`;
    el.onclick = () => {
      if (S.cfg.bucketsTop && p.kind === "mutual") { setSelProject(p.id); if (S.cfg.inspector) inspectorProject(p.id); return; } // strip row is always visible — nothing to frame
      if (S.focused === p.id) { setSelProject(null); closeFocus(); return; } // it.5 — re-click the focused row = close (live: "click the bubble … to close")
      setSelProject(p.id);
      if (S.cfg.bucketsTop) setFocus(p.id); // it.5 — focus view: hide the mutual-swarm strip
      frameItems([p.id]);
      if (S.cfg.inspector) inspectorProject(p.id);
    };
    rb.appendChild(el);
  }
}

/* ── inspector (mockup C) ────────────────────────────────────────────────── */
function inspectorProject(pid) {
  const p = findProject(pid);
  if (!p) return;
  const { members, sharedIn } = jobsFor(p);
  const liveN = p.jobs.filter((j) => j.status === "active" || j.status === "handoff").length;
  const i = $("#inspector .i-body");
  i.innerHTML = `
    <div class="i-sec"><h5>goal</h5>
      <div class="goal">${p.goal ? esc(p.goal) : "no goal — " + (p.kind === "mutual" ? "bucket by design" : "required for projects")}
      <span class="setby">set by · when — append-only history (agents can never write it)</span></div>
    </div>
    <div class="i-sec"><h5>members — share project</h5>
      <div class="mems">${p.members.map((m) => `
        <div class="mem ${m.r === "owner" ? "pinned" : ""}" data-u="${esc(m.u)}">
          <span class="pip ${m.r === "owner" ? "owner" : ""}" style="margin-left:0">${esc(m.u[0].toUpperCase())}</span>
          <span class="who">${esc(m.u)} ${m.r === "owner" ? '<span class="pin">🔒</span>' : ""}</span>
          <button class="rm ins-rm" title="${m.r === "owner" ? "owner is pinned" : "remove"}">✕</button>
          <span class="role">${m.r}</span>
        </div>`).join("")}</div>
      <div class="row" style="margin-top:7px">
        <input id="imemadd" type="text" placeholder="add by username…" style="flex:1;background:var(--bg-panel-3);border:1px solid #444;color:var(--fg);border-radius:5px;padding:5px 8px;font-size:12px" />
        <button class="btn" id="imemaddb">Add</button>
      </div>
    </div>
    <div class="i-sec"><h5>jobs — ${members.length}${sharedIn.length ? " + " + sharedIn.length + " shared-in ⇌" : ""} (${liveN} live)</h5>
      <div class="i-jobs">
        ${[...members, ...sharedIn.map((s) => ({ job: s.job, from: s.from }))].sort((a, b) =>
            (a.job || a).status === "active" ? -1 : 1).map((x) => {
            const j = x.job || x;
            return `<div class="i-job ${j.status === "active" ? "active" : ""}" data-job="${j.id}">
              <span class="dot ${j.status === "handoff" ? "handoff" : j.status === "completed" ? "completed" : ""}"></span>
              <span class="tt">${esc(j.task)}${x.from ? ` <span style="color:var(--link-share)">⇌ ${esc(x.from.name)}</span>` : ""}</span>
              <span class="st">${(STATUS[j.status] || {}).label || j.status}</span></div>`;
          }).join("")}
      </div>
    </div>`;
  /* it.14 — the actions bar is a PINNED FOOTER (#i-actions, outside the scrollable
     .i-body): always visible at the bottom of the inspector, no scrolling required
     (user: "the actions menu when a project is highlighted should always be visible
     at the bottom, not require you to scroll down"). "Open project details" (2a)
     opens the selection in the board view = the it.5 focus view (project framed in
     the canvas, strip hidden, Esc / empty canvas closes). */
  const a = $("#inspector #i-actions");
  a.innerHTML = `
    <div class="a-primary"><button class="btn" id="ia-open">⛶ Open project details</button></div>
    <div class="a-grid">
      <button class="btn" id="ia-share">⇄ Share…</button>
      <button class="btn" id="ia-report">📄 Report…</button>
      <button class="btn" id="ia-deliver">✓ Delivered</button>
      <button class="btn" id="ia-archive">🗄 Archive…</button>
    </div>`;
  a.hidden = false;
  const add = () => {
    const u = $("#imemadd").value.trim().toLowerCase();
    if (!u) return;
    if (u === "ghost") return toast(`<b>404</b> — unknown user`);
    if (p.members.some((m) => m.u === u)) return toast(`<b>409</b> — already a member`);
    if (BR()) {
      const bb = BR();
      if (bb.readOnly) return toast(READONLY_MSG);
      bb.addMember(p.name, u)
        .then(() => bb.refresh())
        .then(() => { toast(`added <b>${esc(u)}</b> — shared ring + pips updated`, { undo: () => bb.removeMember(p.name, u).then(() => bb.refresh()).catch(UNDO_FAIL) }); inspectorProject(pid); })
        .catch((e) => toast(LIVE_ERR(e)));
      return;
    }
    p.members.push({ u, r: "member" });
    toast(`added <b>${esc(u)}</b> — shared ring + pips updated`, { undo: () => { p.members = p.members.filter((m) => m.u !== u); render(); inspectorProject(pid); } });
    render(); inspectorProject(pid);
  };
  $("#imemaddb").onclick = add;
  $("#imemadd").addEventListener("keydown", (e) => e.key === "Enter" && add());
  $$(".ins-rm", i).forEach((b) => {
    b.onclick = () => {
      const u = b.closest(".mem").dataset.u;
      const m = p.members.find((x) => x.u === u);
      if (m && m.r === "owner") return toast(`<b>403</b> — owner is pinned (server rule)`);
      if (!m) return;
      if (BR()) {
        const bb = BR();
        if (bb.readOnly) return toast(READONLY_MSG);
        bb.removeMember(p.name, u)
          .then(() => bb.refresh())
          .then(() => { toast(`removed <b>${esc(u)}</b> from “${esc(p.name)}”`, { undo: () => bb.addMember(p.name, u).then(() => bb.refresh()).catch(UNDO_FAIL) }); inspectorProject(pid); })
          .catch((e) => toast(LIVE_ERR(e)));
        return;
      }
      p.members = p.members.filter((x) => x.u !== u);
      toast(`removed <b>${esc(u)}</b> from “${esc(p.name)}”`, { undo: () => { p.members.push(m); render(); inspectorProject(pid); } });
      render(); inspectorProject(pid);
    };
  });
  $("#ia-open").onclick = () => {
    /* it.14 (2a) — open the selected project in the board view (it.5 focus view).
       A ⇌ bucket stays in its pinned top strip — frame it in place instead. */
    if (S.cfg.bucketsTop && p.kind === "mutual") { frameItems([p.id]); return; }
    if (S.focused !== p.id) setFocus(p.id);
    frameItems([p.id]);
  };
  $("#ia-share").onclick = (e) => shareManager(p, 80, 120);
  $("#ia-report").onclick = () => {
    if (BR()) return BR().openProjectDetail(p.name); // live: existing project detail window (reports + goal + work types + jobs)
    toast("mock — report (detailed | ludicrous, from the lens)");
  };
  $("#ia-deliver").onclick = () => {
    if (BR()) return liveDeliver(p);
    toast("mock — mark delivered (human-only, locked board)");
  };
  $("#ia-archive").onclick = () => {
    if (BR()) return liveArchive(p);
    toast("mock — archive (undo merge / delete)");
  };
  $$(".i-job", i).forEach((el) => {
    el.onclick = () => {
      const j = findJob(el.dataset.job);
      if (BR()) return BR().openJob(j.id); // live: existing job detail (/job/[id], new tab)
      const r = el.getBoundingClientRect();
      jobDetails(j, Math.min(r.left, innerWidth - 340), r.top);
    };
  });
}
function inspectorEmpty() {
  const a = $("#inspector #i-actions");
  if (a) a.hidden = true; /* it.14 — nothing selected → the actions bar hides too */
  const i = $("#inspector .i-body");
  if (i) i.innerHTML = `<div class="i-sec"><div class="hint" style="font-size:12px">Select a project in the left rail (or a job node on the canvas) to inspect it here.

The unsorted queue above the project list is the required “incoming” area — drag a card onto any project or bucket to file it.</div></div>`;
}

/* ── boards ──────────────────────────────────────────────────────────────── */
function switchBoard(b) {
  if (S.focused) { S.focused = null; const h = $("#focushint"); if (h) h.hidden = true; } // it.5 — focus is per-board; drop it on switch
  S.board = b;
  $$("#tabs button").forEach((t) => t.classList.toggle("on", t.dataset.board === b));
  $$("#tabs .cnt").forEach((c) => {
    const n = S.data.projects[c.dataset.board]?.length || 0;
    c.textContent = n;
  });
  clearSelection();
  render();
  requestAnimationFrame(() => fitView(false));
}

/* ── init ────────────────────────────────────────────────────────────────── */
function init(cfg) {
  /* dataset — the PROD snapshot (prod-data.js, generated from dokkaebi.db by
     make_prod_seed.py) is the DEFAULT; ?data=demo restores the curated demo
     seed. The header chip switches either way. (mockups only — the live app
     always reads the API) */
  let data = seed(), dataName = "demo", dataMeta = null;
  try {
    const want = new URLSearchParams(location.search).get("data");
    if (window.PROD_SEED && want !== "demo") {
      data = window.PROD_SEED; dataName = "prod"; dataMeta = window.PROD_META || null;
    }
    if (window.SWARM_LIVE && window.PROD_SEED) { // web build: live data ALWAYS comes from the shell/API — ?data=demo never applies in the live app
      data = window.PROD_SEED; dataName = "prod"; dataMeta = null;
    }
  } catch (e) { /* demo fallback */ }
  /* ── TEST EXTRAS (2026-11-30, user: “add 6 fake cards to the unsorted area …
     quick for testing”) — 6 clearly-marked fake jobs appended to the unsorted
     tray in BOTH datasets (prod + demo) so the rail overflow/priority behavior
     (it.10) can be tried immediately. They are status “completed” (they do not
     affect any active-job count). UI-only test aid — drag them into projects
     like any card, or DELETE THIS BLOCK to restore the pure datasets. ── */
  if (!window.SWARM_LIVE) { // web build: the 6 TEST cards are a mockup-only test aid — never ship to live
    const TEST_EXTRAS = [
      ["t1", "TEST card 1 — fake, for testing", "ops"],
      ["t2", "TEST card 2 — fake, for testing", "writing"],
      ["t3", "TEST card 3 — fake, for testing", "code"],
      ["t4", "TEST card 4 — fake, for testing", "data"],
      ["t5", "TEST card 5 — fake, for testing", "planning"],
      ["t6", "TEST card 6 — fake, for testing", "research"],
    ];
    for (const [id, task, wt] of TEST_EXTRAS)
      data.unsorted.push({ id: "fake-" + id, task, status: "completed", workType: wt,
        agent: "test", model: "bionic-local", tokensIn: 18400, tokensOut: 9200,
        updated: "now", home: null, sharedWith: [], handoffTo: null, progress: 0 });
  }
  S = { cfg, data, view: { x: 0, y: 0, z: 1 }, board: "active", search: "", dragging: false, selected: null, selProject: null, _settled: {}, focused: null, _dataName: dataName, _dataMeta: dataMeta };

  document.documentElement.dataset.theme = cfg.theme || "comfy";

  /* tabs */
  const tabs = $("#tabs");
  const defs = cfg.theme === "board"
    ? [["active", "Active swarms"], ["delivered", "Delivered swarms 🔒"], ["archived", "Archived swarms"]]
    : [["active", "Active"], ["delivered", "Delivered 🔒"], ["archived", "Archived"]];
  tabs.innerHTML = defs.map(([b, l]) =>
    `<button data-board="${b}" class="${b === "active" ? "on" : ""}">${l}<span class="cnt" data-board="${b}">${S.data.projects[b].length}</span></button>`).join("");
  $$("#tabs button").forEach((t) => (t.onclick = () => switchBoard(t.dataset.board)));

  const world = document.createElement("div");
  world.id = "world";
  const canvas = $("#canvas");
  canvas.appendChild(world);
  S.world = world;

  /* pinned mutual-swarm top row (mockup C) — created when bucketsTop is set */
  let stripEl = null;
  if (cfg.bucketsTop) {
    stripEl = document.createElement("div");
    stripEl.id = "mutrow";
    stripEl.innerHTML = '<div id="mutrow-scroll"><div id="mutrow-inner"></div></div>';
    stripEl.hidden = true;
    canvas.appendChild(stripEl);
    $("#mutrow-scroll").addEventListener("scroll", () => updateWires()); // row scroll re-anchors shared wires

    /* it.5 — focus hint chip (live-swarm hint-bar idiom:
       "… click the bubble, Esc, or empty canvas to close · Esc — close",
       SwarmView.tsx:1437-1449) */
    const hint = document.createElement("div");
    hint.id = "focushint";
    hint.hidden = true;
    hint.innerHTML =
      '<span class="fh-ico">⛶</span><span>focused on <b class="fh-name"></b></span>' +
      '<span class="fh-dim">· click empty canvas, or Esc, to close ·</span>' +
      '<button id="fhclose" type="button">Esc — close</button>';
    canvas.appendChild(hint);
    $("#fhclose").onclick = () => closeFocus();
  }

  /* canvas pan */
  canvas.addEventListener("pointerdown", (e) => {
    if (e.target.closest(".node, .group, #minimap, #legend, #mutrow, #focushint")) return;
    closePopovers();
    clearSelection();
    const start = { x: e.clientX, y: e.clientY }, x0 = S.view.x, y0 = S.view.y;
    let moved = false;
    canvas.classList.add("panning");
    const move = (ev) => {
      if (Math.abs(ev.clientX - start.x) + Math.abs(ev.clientY - start.y) > 4) moved = true;
      S.view.x = x0 + ev.clientX - start.x;
      S.view.y = y0 + ev.clientY - start.y;
      applyView();
    };
    const up = () => {
      canvas.classList.remove("panning");
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (!moved && S.focused) closeFocus(); // it.5 — click empty canvas = close focus (live behavior)
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    zoomAt(e.clientX, e.clientY, e.deltaY < 0 ? 1.12 : 1 / 1.12);
  }, { passive: false });
  canvas.addEventListener("contextmenu", (e) => {
    if (e.target.closest(".node, .group")) return; // node/group handlers stopPropagation
    canvasCtx(e);
  });
  if (cfg.dblclick)
    canvas.addEventListener("dblclick", (e) => {
      if (e.target.closest(".node, .group")) return;
      createProjectAt(e.clientX, e.clientY);
    });

  /* node + group events (delegated) — shared by the world AND the pinned bucket strip */
  const graphPointerDown = (e) => {
    const nodeEl = e.target.closest(".node");
    if (nodeEl && e.button === 0) {
      const j = findJob(nodeEl.dataset.job);
      if (j) nodeDrag(e, nodeEl, j);
      return;
    }
    const gEl = e.target.closest(".group");
    if (gEl && e.button === 0) {
      const p = findProject(gEl.dataset.project);
      if (!p) return;
      if (e.target.closest(".g-resize")) {
        if (S.cfg.bucketsTop && p.kind === "mutual") { toast("⇌ mutual swarms are pinned to the top row (mock rule)"); return; }
        return groupResize(e, p);
      }
      if (e.target.closest(".gshare")) { e.stopPropagation(); shareManager(p.id, e.clientX, e.clientY); return; }
      if (e.target.closest(".gmore")) { e.stopPropagation(); groupCtx(e, p); return; }
      const gs = e.target.closest(".gsort");
      if (gs) return; // native select
      if (S.cfg.bucketsTop && p.kind === "mutual") { toast("⇌ mutual swarms are pinned to the top row (mock rule)"); return; }
      groupDrag(e, p);
      return;
    }
  };
  const graphClick = (e) => {
    const nodeEl = e.target.closest(".node");
    if (nodeEl) {
      if (BR()) {
        if (S._nodeDragMoved) { S._nodeDragMoved = false; return; } // release of a drag — not a click
        S._nodeDragMoved = false;
        return BR().openJob(nodeEl.dataset.job); // live: job click → existing job detail (/job/[id], new tab)
      }
      clearSelection();
      nodeEl.classList.add("selected");
      S.selected = nodeEl.dataset.job;
      const j = findJob(nodeEl.dataset.job);
      if (j && cfg.inspector) { /* C: job details in inspector */ }
    } else {
      const gEl = e.target.closest(".group");
      if (gEl) {
        const p = findProject(gEl.dataset.project);
        if (p) { setSelProject(p.id); if (cfg.inspector) inspectorProject(p.id); } // it.14 — the selection glow follows the click
      }
    }
  };
  const graphCtx = (e) => {
    const nodeEl = e.target.closest(".node");
    if (nodeEl) { const j = findJob(nodeEl.dataset.job); if (j) return nodeCtx(e, j); }
    const gEl = e.target.closest(".group");
    if (gEl) { const p = findProject(gEl.dataset.project); if (p) return groupCtx(e, p); }
  };
  const graphChange = (e) => {
    const gs = e.target.closest(".gsort");
    if (gs) {
      const gEl = e.target.closest(".group");
      const p = findProject(gEl.dataset.project);
      if (p) { p.sort = gs.value; layoutGroup(p, true); render(); toast(`“${esc(p.name)}” sorted by ${gs.value}`); }
    }
  };
  for (const host of [world, stripEl].filter(Boolean)) {
    host.addEventListener("pointerdown", graphPointerDown);
    host.addEventListener("click", graphClick);
    host.addEventListener("contextmenu", graphCtx);
    host.addEventListener("change", graphChange);
  }

  /* toolbar */
  $("#btn-fit")?.addEventListener("click", () => fitView());
  $("#btn-tidy")?.addEventListener("click", tidyUp);
  $("#btn-zoomout")?.addEventListener("click", () => { const r = $("#canvas").getBoundingClientRect(); zoomAt(r.left + r.width / 2, r.top + r.height / 2, 1 / 1.15); });
  $("#btn-zoomin")?.addEventListener("click", () => { const r = $("#canvas").getBoundingClientRect(); zoomAt(r.left + r.width / 2, r.top + r.height / 2, 1.15); });
  $("#btn-dock")?.addEventListener("click", () => $("#dock")?.classList.toggle("collapsed"));
  const search = $("#search");
  if (search) search.addEventListener("input", () => {
    S.search = search.value.trim();
    applySearch();
    if (S.search) {
      const hits = S.data.projects[S.board].filter((p) =>
        p.name.toLowerCase().includes(S.search.toLowerCase()) ||
        p.jobs.some((j) => j.task.toLowerCase().includes(S.search.toLowerCase())));
      if (hits.length) frameItems(hits.map((p) => p.id));
    }
  });

  /* dock collapse */
  const dockHead = $("#dock .d-head");
  if (dockHead) dockHead.addEventListener("click", (e) => {
    if (e.target.closest("input, button")) return;
    $("#dock").classList.toggle("collapsed");
  });

  /* it.7 — collapsible LEFT MENU (rail, mockup C) — chevron INSIDE the rail (live idiom,
     SwarmView.tsx:1468-1488: tray → 44px strip, interior →/← chevron, never on the canvas) */
  const railTab = $("#rail-tab");
  const stage = $(".stage");
  if (railTab && stage) {
    railTab.onclick = () => {
      const c = stage.classList.toggle("rail-collapsed");
      railTab.textContent = c ? "←" : "→"; // live: trayOpen ? "→" : "←"
      railTab.title = c ? "expand the left menu" : "collapse the left menu";
    };
  }

  /* it.6 — collapsible INCOMING · UNSORTED (rail, mockup C) — frees screen space */
  const incSec = $("#rail .r-body.incoming")?.closest(".r-sec");
  if (incSec) {
    const incHead = incSec.querySelector(".r-head");
    incHead.classList.add("inc-toggle");
    incHead.title = "click to collapse / expand (frees screen space)";
    incHead.addEventListener("click", () => { incSec.classList.toggle("inc-collapsed"); layoutRail(); }); // it.9b — re-snap the split
  }

  /* it.9b — re-run the item-aware rail split when the window resizes */
  let _railRt = 0;
  window.addEventListener("resize", () => {
    cancelAnimationFrame(_railRt);
    _railRt = requestAnimationFrame(layoutRail);
  });

  /* minimap */
  const mm = $("#minimap");
  if (mm) {
    mm.addEventListener("pointerdown", (e) => {
      minimapJump(e.clientX, e.clientY);
      const move = (ev) => minimapJump(ev.clientX, ev.clientY);
      const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
    });
  }

  /* global */
  if (!window.__SWARM_GRID_GLOBALS) { // web build: attach once — survives shell re-init across view toggles
    window.__SWARM_GRID_GLOBALS = true;
    window.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      closePopovers();
      if (S && S.focused) closeFocus(); // it.5 — Esc closes the focus view (live: "Esc — close")
      clearSelection();                 // it.14 — Esc always clears the project selection/glow too
    });
    window.addEventListener("pointerdown", (e) => {
      if (!e.target.closest("#ctx, .pop")) closePopovers();
    }, true);
  }

  /* dataset chip (header) — shows which dataset is live; click to switch (prod ↔ demo) */
  const header = $("header.top");
  if (header && window.PROD_SEED && !window.SWARM_LIVE) { // web build: live data always comes from the API
    const chip = document.createElement("span");
    chip.id = "datchip";
    const paint = () => {
      const P = S.data.projects;
      chip.textContent = (S._dataName === "prod" ? "📦 prod · " : "🧪 demo · ") +
        (P.active.length + P.delivered.length + P.archived.length) + " projects";
      chip.title = (S._dataName === "prod"
        ? "prod snapshot from dokkaebi.db — click for the demo seed"
        : "curated demo seed — click for the prod snapshot") +
        (S._dataMeta ? " (snapshot " + S._dataMeta.snapshot_at + ")" : "");
    };
    chip.onclick = () => {
      const want = S._dataName === "prod" ? "demo" : "prod";
      location.search = "?data=" + want;
      location.reload();
    };
    paint();
    S._paintDatchip = paint;
    header.appendChild(chip);
  }

  renderDock();
  renderRailProjects();
  if (cfg.inspector) inspectorEmpty();
  render();
  requestAnimationFrame(() => fitView(false));
}

/* web build — re-seed the dataset from live data without losing the view:
   selection, focus, board, zoom/pan and expanded caps are carried over
   (render() re-applies .sel after recreating groups — the it.14 pattern). */
function setDataset(data) {
  if (!S) return;
  const keep = new Map();
  for (const list of Object.values(S.data.projects))
    for (const p of list) keep.set(p.id, !!p._expanded);
  for (const list of Object.values(data.projects))
    for (const p of list) if (keep.get(p.id)) p._expanded = true;
  S.data = data;
  if (S.selProject && !findProject(S.selProject)) S.selProject = null;
  if (S.focused && !findProject(S.focused)) { S.focused = null; const h = $("#focushint"); if (h) h.hidden = true; }
  render();
}

window.SwarmMock = {
  init, render, fitView, tidyUp, findProject, findJob, toast, shareManager, createProjectAt, frameItems, setDataset,
  dataset() { // which dataset is live + shape (used by the verify suite + chip)
    if (!S) return null;
    const P = S.data.projects;
    const jobs = Object.values(P).reduce((n, l) => n + l.reduce((m, p) => m + p.jobs.length, 0), 0);
    const shared = [];
    for (const list of Object.values(P)) for (const p of list) if (p.kind === "mutual")
      for (const j of p.jobs) if ((j.sharedWith || []).length) shared.push({ bucket: p.name, sw: j.sharedWith.length });
    const activeJobs = Object.values(P).reduce((n, l) => n + l.reduce((m, p) => m + p.jobs.filter((j) => j.status === "active").length, 0), 0)
      + S.data.unsorted.filter((j) => j.status === "active").length;
    return { name: S._dataName, projects: { active: P.active.length, delivered: P.delivered.length, archived: P.archived.length },
             jobs, unsorted: S.data.unsorted.length, shared, activeJobs, meta: S._dataMeta || null };
  },
  get focused() { return S ? S.focused : null; },
  get selProject() { return S ? S.selProject : null; }, /* it.14 — selected project (verify suite) */
  selectProject(pid) { setSelProject(pid); },          /* it.14 — select / deselect (null clears) */
};
