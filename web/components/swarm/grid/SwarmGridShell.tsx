"use client";

/**
 * SwarmGridShell — the approved mockup C (board-style grid surface) running LIVE.
 *
 * Deployment plan (docs/mockups/swarm-comfy/DEPLOY_PLAN.md, approved 2026-11-30):
 * Approach B — a thin React shell embedding the VERIFIED mockup engine
 * (docs/mockups/swarm-comfy, spec oracle verify_i3.py 157/157). The web build of
 * the engine is /swarm-grid/core.js (web/public/swarm-grid/) + the design system
 * /swarm-grid/core.css. This shell:
 *   1. renders the c-focus.html skeleton (STATIC — the engine owns the DOM inside
 *      those containers; React never re-renders different children into them),
 *   2. builds the engine's data shape from live API data (shell jobs/projects +
 *      projectDetail for mutual buckets / delivered snapshots — no TEST extras),
 *   3. provides window.SwarmBridge — real API-backed mutations (move / link /
 *      unlink / create / delete / members / deliver / restore / archive /
 *      unarchive / merge) + the view-as read-only gate + refresh (re-seed without
 *      losing selection/focus/zoom — the engine's setDataset),
 *   4. reuses the EXISTING live flows: job click → /job/[id] in a new tab;
 *      "📄 Report…" / "details…" → the existing SwarmCard window (goal · work
 *      types · lens · 4-level reports + archive · jobs).
 *
 * UI-ONLY: every action maps to an endpoint that already exists in web/lib/api.ts.
 * Surface switching lives in the Admin console (Board & display) per the user's
 * deployment decision — grid is the default surface.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, Job, Project, ProjectKind } from "../../../lib/api";
import { ago } from "../../ui";
import { useShell } from "../../AppShell";
import { SwarmCard } from "../SwarmCard";

declare global {
  interface Window {
    SwarmMock?: any;
    SwarmBridge?: any;
    SWARM_LIVE?: boolean;
    __SWARM_GRID_GLOBALS?: boolean;
    PROD_SEED?: any;
    PROD_META?: any;
  }
}

/* deterministic name → colour, EXACTLY as make_prod_seed.py (sha256(name) % 12) */
const PALETTE = ["#5a8ac2", "#5fae6e", "#8a6ac2", "#c2854a", "#b05a8a", "#4aa8a0", "#8aa64a", "#b05a5a", "#6a8a4a", "#4a8ac2", "#a86ac2", "#c2a44a"];
async function colorFor(name: string): Promise<string> {
  try {
    const buf = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(name)));
    let h = 0;
    for (const b of buf) h = (h * 256 + b) % PALETTE.length;
    return PALETTE[h];
  } catch {
    let h = 7;
    for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0;
    return PALETTE[h % PALETTE.length];
  }
}

/* 3-column default layout (make_prod_seed.layout) — the engine re-stacks per
   column on every render (resolveGroupLayout), so this only seeds the columns. */
function layout3(plist: any[]) {
  const x0 = 60, y0 = 60, gap = 60, w = 520, cols = 3;
  let y = y0;
  for (let i = 0; i < plist.length; i += cols) {
    const row = plist.slice(i, i + cols);
    for (let c = 0; c < row.length; c++) {
      row[c].x = x0 + c * (w + gap);
      row[c].y = y;
      row[c].w = w;
      row[c].h = Math.max(180, Math.min(640, 120 + row[c].jobs.length * 54));
    }
    y += Math.max(...row.map((p: any) => p.h)) + gap;
  }
}

function loadScript(src: string): Promise<void> {
  return new Promise((resolve, reject) => {
    if (window.SwarmMock) return resolve(); // already loaded (came back from another surface)
    const s = document.createElement("script");
    s.src = src;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error("failed to load " + src));
    document.head.appendChild(s);
  });
}

/* c-focus.html's inline chrome wiring (＋ project button · the ⓘ legend box) —
   everything else is attached by the engine's init(). */
function wireChrome() {
  const btnNew = document.getElementById("btn-new");
  const canvas = document.getElementById("canvas");
  btnNew?.addEventListener("click", () => {
    const r = canvas!.getBoundingClientRect();
    window.SwarmMock?.createProjectAt(r.left + r.width / 2, r.top + r.height / 2);
  });
  const lg = document.getElementById("legend");
  const tg = lg?.querySelector("#legend-toggle");
  tg?.addEventListener("click", (e: any) => {
    e.stopPropagation();
    lg?.classList.toggle("open");
  });
  lg?.addEventListener("click", (e: Event) => e.stopPropagation());
  if (lg) {
    document.addEventListener("click", (e) => {
      if (!lg.contains(e.target as Node)) lg.classList.remove("open");
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") lg.classList.remove("open");
    });
  }
}

/* the approved mockup C config (c-focus.html) */
const BOARD_CFG = {
  theme: "board", // current swarm-board visual & colour language (core.css BOARD THEME)
  grid: true, // auto-arranged inside groups (tidy by default)
  inspector: true, // right-side inspector (goal / share / jobs / actions)
  rail: true, // left rail: incoming queue + projects (also a drop target)
  bucketsTop: true, // mutual swarms pinned to a top row, left→right
  promptCreate: true, // drop on empty board space → "create a project?" prompt
  overflow: true, // bounded groups — buckets cap at 2, projects at 6
  sortUI: false,
};

export function SwarmGridShell() {
  const { jobs, projects: rows, me, refresh } = useShell();
  const [ready, setReady] = useState(false);
  const [bootErr, setBootErr] = useState("");
  const [detailOpen, setDetailOpen] = useState<string | null>(null); // project name → SwarmCard modal
  const meRef = useRef(me);
  meRef.current = me;
  const jobsRef = useRef(jobs);
  jobsRef.current = jobs;
  const rowsRef = useRef(rows);
  rowsRef.current = rows;
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;
  const lastSeedRef = useRef("");
  const sharedInRef = useRef<Record<string, string[]>>({});
  const bootedRef = useRef(false);

  /** live data → engine data shape (mirrors make_prod_seed.py; live names ARE the ids). */
  const buildSeed = useCallback(async () => {
    const jobs = jobsRef.current;
    const rows = rowsRef.current;
    const jobById: Record<string, Job> = {};
    for (const j of jobs) jobById[j.id] = j;
    const toJob = (j: Job, home: string | null, sw: string[] = []) => ({
      id: j.id,
      task: j.task,
      status: j.status,
      workType: j.work_type || null,
      agent: j.agent?.name || "—",
      model: j.agent?.model || "",
      tokensIn: j.tokens_in || 0,
      tokensOut: j.tokens_out || 0,
      updated: ago(j.updated_at),
      home,
      sharedWith: sw,
      handoffTo: null,
      progress: (j.progress || 0) / 100, // live is 0–100; the engine wants a fraction
    });
    const boards: Record<string, any[]> = { active: [], delivered: [], archived: [] };
    const projByName: Record<string, any> = {};
    for (const p of rows) {
      const board = p.archived ? "archived" : p.delivered ? "delivered" : "active";
      const members = jobs.filter((j) => j.project === p.name).map((j) => toJob(j, p.name));
      const obj = {
        id: p.name,
        name: p.name,
        kind: p.kind,
        goal: p.goal,
        color: "#5a8ac2", // filled below (async hash)
        x: 0,
        y: 0,
        w: 520,
        h: 200,
        members: p.members?.length
          ? p.members.map((m) => ({ u: m.username, r: m.role }))
          : [{ u: meRef.current?.username || "you", r: "owner" }],
        jobs: members,
        sort: "updated",
        locked: !!p.delivered,
        deleted: !!p.archived,
      };
      boards[board].push(obj);
      projByName[p.name] = obj;
    }
    await Promise.all(Object.values(projByName).map(async (obj: any) => {
      obj.color = await colorFor(obj.name);
    }));
    /* shared links (bucket → projects) + delivery snapshots: only mutual buckets
       and delivered projects need a detail fetch — member jobs already come from
       the shell's jobs array (no per-project fetches, no TEST extras in live). */
    sharedInRef.current = {};
    await Promise.all(
      rows.filter((p) => p.kind === "mutual" || p.delivered).map(async (p) => {
        let d: Project;
        try {
          d = await api.projectDetail(p.name);
        } catch {
          return; // transient — the next refresh retries
        }
        const obj = projByName[p.name];
        if (!obj) return;
        const known = new Set(obj.jobs.map((x: any) => x.id));
        for (const cj of d.jobs) {
          const j = jobById[cj.job_id];
          const existing = obj.jobs.find((x: any) => x.id === cj.job_id);
          if (existing) {
            if ((cj.shared_with || []).length) existing.sharedWith = [...cj.shared_with];
            continue;
          }
          if (!known.has(cj.job_id)) {
            known.add(cj.job_id);
            obj.jobs.push(
              j
                ? toJob(j, cj.home || p.name, cj.shared_with)
                : {
                    id: cj.job_id,
                    task: cj.task,
                    status: cj.status,
                    workType: cj.work_type || null,
                    agent: "—",
                    model: "",
                    tokensIn: 0,
                    tokensOut: 0,
                    updated: ago(cj.updated_at),
                    home: cj.home || p.name,
                    sharedWith: cj.shared_with || [],
                    handoffTo: null,
                    progress: 0,
                  },
            );
          }
        }
        const sharedIn = d.jobs
          .filter((cj) => (cj.shared_with || []).includes(p.name) && (cj.home || "") !== p.name)
          .map((cj) => cj.job_id);
        if (sharedIn.length) sharedInRef.current[p.name] = sharedIn;
      }),
    );
    /* ordering (make_prod_seed): active = busy first, then mutuals (strip
       left→right); delivered/archived alphabetical. */
    const act = boards.active.filter((x) => x.kind !== "mutual");
    const mut = boards.active.filter((x) => x.kind === "mutual");
    act.sort((a, b) => b.jobs.length - a.jobs.length || a.name.localeCompare(b.name));
    mut.sort((a, b) => a.name.localeCompare(b.name));
    boards.active = act.concat(mut);
    boards.delivered.sort((a, b) => a.name.localeCompare(b.name));
    boards.archived.sort((a, b) => a.name.localeCompare(b.name));
    for (const b of Object.values(boards)) layout3(b);
    return {
      projects: boards,
      unsorted: jobs.filter((j) => !j.project).map((j) => toJob(j, null)), // live tray semantics (SwarmView.tsx:193)
    };
  }, []);

  /* ── the LIVE BRIDGE — window.SwarmBridge (the web core.js mutation sites call it) ──
     readOnly = view-as (AppShell banner: "Every write is refused (403)").
     refresh = re-fetch shell data, then re-seed the engine (setDataset keeps
     selection / focus / zoom / expanded caps). */
  const bridge = useRef<any>(null);
  if (!bridge.current) {
    bridge.current = {
      get readOnly() {
        return !!meRef.current?.viewing_as;
      },
      refresh: async () => {
        await refreshRef.current(); // AppShell.load — jobs/projects/me from the API
        await rebuild();
      },
      move: (jobId: string, project: string) => api.moveJob(jobId, project),
      link: (jobId: string, name: string) => api.linkJob(jobId, name),
      unlink: (jobId: string, name: string) => api.unlinkJob(jobId, name),
      createProject: (p: { name: string; kind: string; goal: string | null }) =>
        api.createProject({ name: p.name, kind: (p.kind === "mutual" ? "mutual" : "project") as ProjectKind, goal: p.goal ?? undefined }),
      deleteProject: async (name: string) => {
        try {
          await api.deleteProject(name);
        } catch (e: any) {
          if (/409/.test(String(e && e.message))) {
            await api.archiveProject(name); // archived state is the safety gate
            await api.deleteProject(name);
          } else throw e;
        }
      },
      addMember: (name: string, username: string) => api.addMember(name, username),
      removeMember: (name: string, username: string) => api.removeMember(name, username),
      deliver: (name: string) => api.deliverProject(name),
      restore: (name: string, reason: string) => api.restoreProject(name, reason),
      archive: (name: string) => api.archiveProject(name),
      unarchive: (name: string) => api.unarchiveProject(name),
      merge: (name: string, target: string) => api.archiveProject(name, target),
      openJob: (id: string) => window.open("/job/" + id, "_blank"), // existing job detail (deployment decision 6)
      openProjectDetail: (name: string) => setDetailOpen(name), // existing detail window (deployment decision 3)
    };
  }

  async function rebuild() {
    const seed = await buildSeed();
    const s = JSON.stringify(seed);
    if (s === lastSeedRef.current) return;
    lastSeedRef.current = s;
    if (window.SwarmMock?.setDataset) window.SwarmMock.setDataset(seed);
  }

  /* ── boot (once per mount) ─────────────────────────────────────────────── */
  useEffect(() => {
    if (bootedRef.current) return;
    bootedRef.current = true;
    let cancelled = false;
    (async () => {
      try {
        await loadScript("/swarm-grid/core.js");
        if (cancelled) return;
        window.SWARM_LIVE = true;
        window.SwarmBridge = bridge.current;
        const seed = await buildSeed();
        if (cancelled) return;
        lastSeedRef.current = JSON.stringify(seed);
        window.PROD_SEED = seed; // engine init() reads this as its dataset (live mode)
        wireChrome();
        window.SwarmMock.init(BOARD_CFG);
        setReady(true);
      } catch (e: any) {
        if (!cancelled) setBootErr(e?.message || String(e));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [buildSeed]);

  /* ── live refresh: the shell's data (useLive socket ticks) changed → re-seed ──
     Fingerprint comparison: only re-seed when something the engine shows actually
     changed (avoids a re-render storm on idle socket noise). */
  const jobsFp = useMemo(
    () => jobs.map((j) => j.id + ":" + j.status + ":" + (j.project || "") + ":" + (j.progress || 0)).join("|"),
    [jobs],
  );
  const rowsFp = useMemo(
    () =>
      rows
        .map((p) => p.name + ":" + p.kind + (p.archived ? "a" : "") + (p.delivered ? "d" : "") + ":" + p.job_count + ":" + (p.shared_in_count || 0) + ":" + (p.goal || "") + ":" + (p.members?.length || 0))
        .join("|"),
    [rows],
  );
  useEffect(() => {
    if (!ready) return;
    let cancelled = false;
    (async () => {
      try {
        const seed = await buildSeed();
        if (cancelled) return;
        const s = JSON.stringify(seed);
        if (s === lastSeedRef.current) return;
        lastSeedRef.current = s;
        window.SwarmMock.setDataset(seed); // selection / focus / zoom / expansion survive
      } catch {
        /* transient — the next tick retries */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [jobsFp, rowsFp, ready, buildSeed]);

  /* jobs for the existing detail window: members + shared-in (bucket jobs linked here) */
  const jobsForProject = useCallback((name: string): Job[] => {
    const out: Job[] = jobsRef.current.filter((j) => j.project === name);
    for (const id of sharedInRef.current[name] || []) {
      const j = jobsRef.current.find((x) => x.id === id);
      if (j && !out.some((x) => x.id === j.id)) out.push(j);
    }
    return out;
  }, []);

  return (
    <div className="h-full w-full">
      <link rel="stylesheet" href="/swarm-grid/core.css" />
      {/* ── engine skeleton (c-focus.html) — STATIC on every React render ────── */}
      <div id="app">
        <header className="top">
          <span className="brand">
            <span className="logo" />
            dokkaebi · swarm
          </span>
          <span className="mock-badge">LIVE · GRID SURFACE</span>
          <span className="spacer" />
          <div className="tabs" id="tabs" />
          <div className="toolbar">
            <button className="tbtn" id="btn-new" title="new project or bucket">
              ＋ project
            </button>
            <button className="tbtn" id="btn-fit" title="fit view">
              ⛶ fit
            </button>
            <button className="tbtn" id="btn-zoomout">
              −
            </button>
            <span className="zoomlab" id="zoomlab">
              100%
            </span>
            <button className="tbtn" id="btn-zoomin">
              ＋
            </button>
          </div>
        </header>

        <main className="stage">
          <aside id="rail">
            <div className="r-top">
              <span className="r-top-t">MENU</span>
              <span className="spacer" />
              <button id="rail-tab" type="button" title="collapse / expand the left menu">
                →
              </button>
            </div>
            <div className="r-sec">
              <div className="r-head">
                <span className="chev">▾</span>
                INCOMING · UNSORTED <span className="cnt inc-cnt">0</span>
              </div>
              <div className="r-body incoming" />
            </div>
            <div className="r-sec">
              <div className="r-head">
                PROJECTS <span style={{ marginLeft: "auto", fontSize: 10 }}>click to focus</span>
              </div>
              <div className="r-body projects" />
            </div>
          </aside>

          <div id="canvas">
            <div id="legend">
              <button id="legend-toggle" title="legend & quick help" aria-label="legend">
                ⓘ
              </button>
              <div id="legend-body">
                <div className="lg-sec">status chips</div>
                <div className="lg-row">
                  <span className="lg-ic">
                    <span className="lg-chip live">● live</span>
                  </span>
                  agent working now
                </div>
                <div className="lg-row">
                  <span className="lg-ic">
                    <span className="lg-chip mut">⇌ mutual</span>
                  </span>
                  shared bucket · pinned top row
                </div>
                <div className="lg-row">
                  <span className="lg-ic">
                    <span className="lg-chip del">🔒 delivered</span>
                  </span>
                  locked board (read-only)
                </div>
                <div className="lg-row">
                  <span className="lg-ic">
                    <span className="lg-chip arc">archived</span>
                  </span>
                  desaturated · read-only
                </div>
                <div className="lg-sec">job status dots</div>
                <div className="lg-row">
                  <span className="lg-ic">
                    <i className="lg-dot" style={{ background: "#34d399" }} />
                  </span>
                  active
                </div>
                <div className="lg-row">
                  <span className="lg-ic">
                    <i className="lg-dot" style={{ background: "#38bdf8" }} />
                  </span>
                  handoff
                </div>
                <div className="lg-row">
                  <span className="lg-ic">
                    <i className="lg-dot" style={{ background: "#10b981" }} />
                  </span>
                  completed
                </div>
                <div className="lg-row">
                  <span className="lg-ic">
                    <i className="lg-dot" style={{ background: "#fb7185" }} />
                  </span>
                  failed
                </div>
                <div className="lg-sec">wires</div>
                <div className="lg-row">
                  <span className="lg-ic">
                    <i className="lg-wire share" />
                  </span>
                  shared · bucket → project
                </div>
                <div className="lg-row">
                  <span className="lg-ic">
                    <i className="lg-wire flow" />
                  </span>
                  live work (streaming)
                </div>
                <div className="lg-row">
                  <span className="lg-ic">
                    <i className="lg-wire" />
                  </span>
                  handoff / resume chain
                </div>
                <div className="lg-sec">quick help</div>
                <div className="lg-note">
                  drag a card → a project, a bucket ⇌, <b>or the left list</b> to file it · drop on <b>empty space</b> = create a project ·
                  on the <b>⇌ strip</b> (off-bucket) = create a bucket — card files in · bucket job → project = <b>share or move</b> ·
                  <b>⇄</b> share project (add/remove members) · mutual swarms: pinned top row, zooms with the board, scroll if they
                  overflow · wheel = zoom · drag canvas = pan · Esc = clear
                </div>
              </div>
            </div>
          </div>

          <aside id="inspector">
            <div className="i-head">
              <div className="i-title">INSPECTOR</div>
              <div className="i-kind">selected project — share, goal, actions</div>
            </div>
            <div className="i-body" />
            <div id="i-actions" hidden />
          </aside>
        </main>
      </div>

      <div id="toasts" />
      <div id="ghost" />
      <div id="selrect" />
      <div id="ctx" />

      {bootErr && (
        <div className="m-3 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
          The grid surface failed to load: {bootErr} — pick another surface in <b>Admin → Board &amp; display</b>.
        </div>
      )}

      {/* the EXISTING project detail window (reports + goal + work types + jobs) —
          the inspector's "📄 Report…" and the group context menu's "details…"/
          "report…" open it (deployment decision 3: reuse the existing flows) */}
      {detailOpen && (
        <SwarmCard
          name={detailOpen}
          jobs={jobsForProject(detailOpen)}
          onClose={() => setDetailOpen(null)}
          onOpenJob={(id: string) => window.open("/job/" + id, "_blank")}
          onToast={(m: string) => {
            window.SwarmMock?.toast(m);
          }}
        />
      )}
    </div>
  );
}
