/* ============================================================
   Dokkaebi — Report PDF Template (v1 mockup)
   Consumes window.REPORT — the exact payload of
   GET /api/v1/projects/{name}/summaries/{id} (+ project name):

     { project, meta: { id, level, window, range_from, range_to,
                        model, job_count, event_count,
                        created_by, created_at }, markdown }

   Template rule: the report's first H1 (redundant with the header
   band) is normalized away. Everything else renders as styled
   markdown, so ANY LLM-written report follows the same template.
   ============================================================ */
"use strict";

/* Logo: prefer the inlined data URI (logo.js) — self-contained, no path fragility. */
const LOGO_SRC = (typeof window !== "undefined" && window.LOGO_DATAURI) || "../../../Images/Logos/dok_logo-live.png";

/* Job deep-links: reports carry short ids (job·c968ad01); the app links on full UUIDs.
   window.JOB_LINKS = { "c968ad01": "<full-uuid>", ... } (resolved by the API/DB in phase 2).
   window.JOB_BASE_URL defaults to the dev web app (port 3000, /job/[id] route). */
const JOB_BASE = (typeof window !== "undefined" && window.JOB_BASE_URL) || "http://localhost:3000";
const JOB_LINKS = (typeof window !== "undefined" && window.JOB_LINKS) || {};

/* Heading renames applied at render time (archived markdown stays untouched). */
const HEADING_ALIASES = { "shared with": "Collaborators" };

function truncate(s, n) {
  s = String(s).trim();
  return s.length > n ? s.slice(0, n - 1).trimEnd() + "\u2026" : s;
}

function jobChip(chip, short, name) {
  const full = JOB_LINKS[short];
  const nameHtml = name ? `<span class="jobname">${esc(name)}</span>` : "";
  const inner = `<span class="jobid">${chip}</span>${nameHtml}`;
  return full
    ? `<a class="joblink" href="${JOB_BASE}/job/${full}">${inner}</a>`
    : `<span class="joblink">${inner}</span>`;
}

/* Event lines carry a trailing "| data={json}" — format it for humans:
   flat object → key/value block; nested or unparseable → pretty code block. */
const DATA_MARKER = "| data=";
function renderDataBody(body) {
  let obj = null;
  try { obj = JSON.parse(body); } catch { obj = null; }
  if (obj && typeof obj === "object" && !Array.isArray(obj) && Object.values(obj).every((v) => v === null || typeof v !== "object")) {
    return `<div class="evdata">` + Object.entries(obj).map(([k, v]) =>
      `<div class="evdata-row"><span class="k">${esc(k)}</span><span class="v">${esc(String(v))}</span></div>`).join("") + `</div>`;
  }
  const pretty = obj !== null ? JSON.stringify(obj, null, 1) : body;
  return `<pre class="evdata-pre">${esc(pretty)}</pre>`;
}
const $ = (sel) => document.querySelector(sel);

const LEVEL_LABEL = { short: "Short", medium: "Medium", detailed: "Detailed", ludicrous: "Ludicrous (full record)" };
const WINDOW_LABEL = { "1h": "last hour", "1d": "last 24 h", "1w": "last 7 days", "1q": "last quarter", custom: "custom range" };
const MODEL_LABEL = { llm: "LLM", template: "offline template", structured: "structured (deterministic)" };
const STATUS_CLASS = { completed: "st-ok", active: "st-run", in_progress: "st-run", running: "st-run", failed: "st-fail", error: "st-fail", queued: "st-wait", pending: "st-wait", review: "st-run", delivered: "st-ok", blocked: "st-fail" };

/* ------------------------------ utils ------------------------------ */

function esc(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function inline(s) {
  s = esc(s);
  s = s.replace(/`([^`]+)`/g, (m, c) => `<code>${c}</code>`);
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/(^|[\s(])_([^_]+)_(?=$|[\s).,!?:;])/g, "$1<em>$2</em>");
  s = s.replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g, '<a href="$2">$1</a>');
  // micro-styling: job ids → chips (mono id, optional name), linked to the Dokkabī job page when a full-id map is provided (safe: exact literal pattern)
  s = s.replace(/<strong>(job·([0-9a-fA-F]{4,8}))<\/strong>/g, (m, chip, short) => jobChip(chip, short));
  s = s.replace(/(^|[\s(])(job·([0-9a-fA-F]{4,8}))(?=[\s),—-]|$)/g, (m, pre, chip, short) => pre + jobChip(chip, short));
  // micro-styling: bare status words in code spans → status chip
  s = s.replace(/<code>(completed|active|in_progress|failed|error|queued|pending|review|delivered|blocked)<\/code>/g,
    (m, w) => `<span class="st ${STATUS_CLASS[w]}">${w}</span>`);
  return s;
}

function fmtWhen(iso) {
  if (!iso) return "—";
  let s = String(iso).trim();
  // server-stored naive UTC: "YYYY-MM-DD HH:MM:SS" → ISO with Z
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(s)) s = s.replace(" ", "T") + "Z";
  const d = new Date(s);
  if (isNaN(d)) return iso;
  const p = (n) => String(n).padStart(2, "0");
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${p(d.getUTCDate())} ${months[d.getUTCMonth()]} ${d.getUTCFullYear()} · ${p(d.getUTCHours())}:${p(d.getUTCMinutes())} UTC`;
}

/* --------------------- markdown → styled HTML ---------------------- */

const STATUS_LINE = /^(completed|active|queued|failed|review|delivered|blocked)\s*[:\-–—]\s*(\d+)/i;
const JOB_LINE_RE = /^\*\*job·([0-9a-fA-F]{8})\*\*\s*(?:\(([^)]*)\)\s*)?—\s*(.*)$/;

/* detailed-level job card — the user-specified format (2026-11-27, "last:" note
   dropped as not needed):
   1) job title & job id   2) type & status   3) agent / user   (rule between jobs) */
function buildJobCard(text) {
  const jm = text.match(JOB_LINE_RE);
  const short = jm[1], workType = jm[2] || "", rest = jm[3];
  let task = rest, tail = "";
  const i2 = rest.lastIndexOf(" — ");
  if (i2 > 0) {
    const cand = rest.slice(i2 + 3);
    if (/^`?(completed|active|in_progress|queued|failed|review|delivered|blocked)/i.test(cand)) {
      task = rest.slice(0, i2); tail = cand;
    }
  }
  tail = tail.replace(/,\s*\$[\d,.]+\s*$/, ""); // cost never shown at this level
  let status = "", agent = "";
  const tm = tail.match(/^`?([a-zA-Z_]+)[`]?,?\s*(.*)$/);
  if (tm && STATUS_CLASS[tm[1].toLowerCase()]) { status = tm[1].toLowerCase(); agent = tm[2].trim(); }
  else if (tail) agent = tail;
  const chip = jobChip(`job·${short}`, short); // id-only chip, deep-linked
  const l2 = [workType ? `<span class="wt">${esc(workType)}</span>` : "",
              status ? `<span class="st ${STATUS_CLASS[status]}">${esc(status)}</span>` : ""]
    .filter(Boolean).join(`<span class="jc-dot">·</span>`);
  return `<div class="jobcard">
  <div class="jc-line1"><span class="jc-title">${inline(task)}</span> ${chip}</div>
  ${l2 ? `<div class="jc-line2">${l2}</div>` : ""}
  ${agent ? `<div class="jc-line3">${inline(agent)}</div>` : ""}
</div>`;
}

function renderMarkdown(md, level) {
  const out = [];
  let list = null; // { type: 'ul'|'ol', indent, buf: [] }
  let h1Skipped = false;

  const flush = () => {
    if (!list) return;
    const ind = list.indent > 0 ? ` style="margin-left:12px"` : "";
    out.push(`<${list.type}${ind}>` + list.buf.map((i) => `<li>${i}</li>`).join("") + `</${list.type}>`);
    list = null;
  };
  const openList = (type, indent, first) => {
    flush();
    list = { type, indent, buf: [first] };
  };

  const lines = String(md).split(/\r?\n/);
  for (let li = 0; li < lines.length; li++) {
    const line = lines[li].replace(/\s+$/, "");
    if (!line.trim()) { flush(); continue; }

    let m;
    if ((m = line.match(/^(#{1,3})\s+(.*)$/))) {
      flush();
      const n = m[1].length;
      if (n === 1 && !h1Skipped) { h1Skipped = true; continue; } // template rule: header band already carries it
      let label = m[2].trim();
      const alias = HEADING_ALIASES[label.toLowerCase()];   // e.g. "Shared with" → "Collaborators"
      if (alias) label = alias;
      out.push(`<h${n}>${inline(label)}</h${n}>`);
      continue;
    }
    if (/^(-{3,}|\*{3,})\s*$/.test(line)) { flush(); out.push("<hr>"); continue; }

    if ((m = line.match(/^(\s*)[-*]\s+(.*)$/))) {
      const text = m[2];
      // detailed level: job lines become 3-line cards (title+id / type·status / agent)
      if (level === "detailed" && m[1].length === 0 && JOB_LINE_RE.test(text)) {
        flush();
        // "last: …" notes are not part of the 3-line card spec (user-dropped 2026-11-27)
        // — consume the line so it never renders as a stray bullet
        if (li + 1 < lines.length && /^\s{2,}[-*]\s+last:/i.test(lines[li + 1].replace(/\s+$/, ""))) li++;
        out.push(buildJobCard(text));
        continue;
      }
      if (list && list.type === "ul" && list.indent === m[1].length) {
        list.buf.push(enhance(text));
      } else {
        openList("ul", m[1].length, enhance(text));
      }
      continue;
    }
    if ((m = line.match(/^(\s*)\d+\.\s+(.*)$/))) {
      const text = m[2];
      if (list && list.type === "ol" && list.indent === m[1].length) {
        list.buf.push(inline(text));
      } else {
        openList("ol", m[1].length, inline(text));
      }
      continue;
    }

    flush();
    const whole = line.trim();
    if (/^_.*_$/u.test(whole)) out.push(`<p class="note"><em>${inline(whole.slice(1, -1))}</em></p>`);
    else out.push(`<p>${inline(line)}</p>`);
  }
  flush();
  return out.join("\n");

  function enhance(text) {
    // Job line: **job·<id>** (type) — task — status, agent, cost
    // → chip carrying the JOB NAME + work type + tail (status/agent/cost)
    const jm = text.match(/^\*\*job·([0-9a-fA-F]{8})\*\*\s*(?:\(([^)]*)\)\s*)?—\s*(.*)$/);
    if (jm) {
      const short = jm[1], workType = jm[2] || "", rest = jm[3];
      let task = rest, tail = "";
      const i = rest.lastIndexOf(" — ");
      if (i > 0) {
        const cand = rest.slice(i + 3);
        if (/^`?(completed|active|in_progress|queued|failed|review|delivered|blocked)/i.test(cand)) {
          task = rest.slice(0, i); tail = cand;
        }
      }
      // full job title, always — wraps inside the chip (matches the ludicrous full-record headings)
      const chip = jobChip(`job·${short}`, short, task);
      const wt = workType ? ` <span class="wt">(${esc(workType)})</span>` : "";
      // detailed (stakeholder) level: drop the trailing cost — not needed for leadership;
      // ludicrous keeps the full record (tokens + cost) by design
      if (level === "detailed") tail = tail.replace(/,\s*\$[\d,.]+\s*$/, "");
      const tailHtml = tail ? `<span class="sep"> — </span>${inline(tail)}` : "";
      return chip + wt + tailHtml;
    }
    // Event data: trailing "| data={json}" → human-readable block
    const di = text.lastIndexOf(DATA_MARKER);
    if (di > 0) {
      return inline(text.slice(0, di)) + renderDataBody(text.slice(di + DATA_MARKER.length));
    }
    const sm = text.match(STATUS_LINE);
    if (sm) {
      const cls = STATUS_CLASS[sm[1].toLowerCase()] || "st-wait";
      return `<span class="st ${cls}">${sm[1]}</span><span class="st-count">${sm[2]}</span>`;
    }
    return inline(text);
  }
}

/* --------------------------- goal band ---------------------------- */

function extractGoal(md) {
  const lines = String(md).split(/\r?\n/);
  for (const l of lines) {
    let m = l.match(/^\*\*Goal:\*\*\s*(.+)$/);
    if (!m) m = l.match(/^\s*-\s*goal:\s*(.+)$/);
    if (m) return m[1].trim();
  }
  return null;
}

/* ------------------------------ render ---------------------------- */

function render() {
  const R = window.REPORT;
  if (!R) { document.body.innerHTML = "<p>Missing window.REPORT</p>"; return; }
  const meta = R.meta || {};
  const goal = extractGoal(R.markdown);
  const noneGoal = !goal || /^(none|n\/a|\(no goal set\))$/i.test(goal);

  const windowVal = meta.window === "custom" && meta.range_from
    ? `${meta.range_from} → ${meta.range_to}`
    : (meta.window || "—");
  const windowSub = meta.window === "custom" ? WINDOW_LABEL.custom : WINDOW_LABEL[meta.window] || "";

  const cells = [
    ["Level", LEVEL_LABEL[meta.level] || meta.level || "—"],
    ["Window", windowVal + (windowSub ? ` <span class="sub">· ${windowSub}</span>` : "")],
    ["Model", MODEL_LABEL[meta.model] || meta.model || "—"],
    ["Jobs", meta.job_count ?? "—"],
    ["Events", meta.event_count ?? "—"],
    ["Prepared by", esc(meta.created_by || "—")],
    ["Generated", fmtWhen(meta.created_at)],
  ];

  // minimal end line: brand + generation fact (project/level/window already in the header & meta strip;
  // internal archive semantics not needed for a leadership deliverable)
  const endLeft = `Dokkabī · Project report`;
  const endRight = `Generated ${fmtWhen(meta.created_at)} · model: ${esc(meta.model || "—")}`;

  document.body.innerHTML = `
  <div class="rpt">
    <header class="rpt-head">
      <div>
        <p class="rpt-eyebrow">Dokkabī — Project report</p>
        <h1 class="rpt-title"><a href="${JOB_BASE}/?project=${encodeURIComponent(R.project || "")}">${esc(R.project || "Untitled project")}</a><span class="bubble-mark">↗</span></h1>
        <div class="rpt-goal ${noneGoal ? "none" : ""}">
          <span class="lbl">Goal</span><span>${esc(goal || "(no goal set)")}</span>
        </div>
      </div>
      <img class="rpt-logo" src="${esc(LOGO_SRC)}" alt="Dokkabī logo">
    </header>
    <hr class="rpt-rule">
    <div class="rpt-meta">
      ${cells.map(([k, v]) => `<div class="cell"><span class="k">${k}</span><span class="v">${v}</span></div>`).join("")}
    </div>
    <main class="rpt-body">${renderMarkdown(R.markdown, meta.level)}</main>
    <footer class="rpt-end"><span>${endLeft}</span><span>${endRight}</span></footer>
  </div>`;
}

document.addEventListener("DOMContentLoaded", render);
if (document.readyState !== "loading") render();
