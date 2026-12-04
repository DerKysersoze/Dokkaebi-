"use client";

/**
 * GridCardsShell — the approved nav-unification grid surface (app-rail mockup
 * v3, approved 2026-12-03) running LIVE. This is decision D1: the mockup
 * bucket/minicard grid BECOMES the `grid` surface (the default). The legacy
 * swarm/graph surfaces are retired (phase 7); the board keeps its classic view.
 *
 * Deployment plan: docs/mockups/nav-unification/DEPLOY_PLAN.md (phase 2).
 * Approach B — a thin React shell embedding the verified mockup engine:
 *   1. renders one static root (#gcroot) — the engine owns the DOM inside it,
 *  React never re-renders different children into it,
 *   2. builds the engine's seed from live API data (shell jobs/projects),
 *   3. provides window.GridBridge — real API-backed actions (move + Undo /
 *  create + goal / openJob / openProject / refresh) + the view-as read-only
 *  gate,
 *   4. reuses the EXISTING live flows: job click → /job/[id] in a new tab;
 *  project header → the existing SwarmCard detail window; mutual header →
 *  MutualCard (jobs + "Shared to" with a link back to the project card —
 *  the approved rule: mutuals show "Shared to", never "Sessions").
 *
 * Extras (my decisions, verify on review):
 *   - pins + groups cycle persist per browser (localStorage),
 *   - ?scale=1 preview: 50 labeled fake projects × 20 jobs + 10 fake mutuals
 *     × 5 jobs (deterministic — the approved 50×20 scaling test, ported from
 *     docs/mockups/nav-unification/scale_test.js). Non-persistent preview,
 *     same precedent as ?theme=.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type Job } from "../../lib/api";
import { useShell } from "../AppShell";
import { MoveMenu, type MoveAnchor, type MoveDest, type MoveJobRef } from "../move/MoveMenu";
import { ProjectMenu, type ProjectMenuRef } from "../project/ProjectMenu";
import { SwarmCard } from "../swarm/SwarmCard";
import { MutualCard } from "./MutualCard";

declare global {
  interface Window {
    GridCards?: any;
    GridBridge?: any;
    dokIcon?: any;
    dokInjectIcons?: any;
  }
}

/* ── ?scale=1 preview data (deterministic — identical on every load) ── */
const SCALE_VERB = ["Implement", "Refactor", "Fix", "Document", "Test", "Migrate", "Optimize", "Review", "Debug", "Ship", "Profile", "Harden"];
const SCALE_NOUN = [
  "the settings panel", "API pagination", "socket reconnect logic", "report template rendering",
  "board filtering", "token accounting", "session heartbeats", "the logo pipeline",
  "invite-code flow", "digest scheduling", "the onboarding checklist", "connection pooling",
  "the audit log view", "cache invalidation", "the export queue",
];
function makeScaleData() {
  let seed = 20261202;
  const rnd = () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const pick = (a: string[]) => a[Math.floor(rnd() * a.length)];
  const ri = (min: number, max: number) => min + Math.floor(rnd() * (max - min + 1));
  const pad = (n: number, w: number) => String(n).padStart(w, "0");
  const WTYPE = ["code", "debug", "planning", "writing", "ops", "review", "support", "custom"];
  const now = Date.now();
  const iso = (ms: number) => {
    const d = new Date(ms);
    return (
      d.getFullYear() + "-" + pad(d.getMonth() + 1, 2) + "-" + pad(d.getDate(), 2) +
      " " + pad(d.getHours(), 2) + ":" + pad(d.getMinutes(), 2) + ":" + pad(d.getSeconds(), 2)
    );
  };
  const projects: any[] = [];
  const jobs: any[] = [];
  // 50 scale projects × 20 jobs (every 5th a long name — truncation test)
  for (let p = 1; p <= 50; p++) {
    const name = "Scale test " + pad(p, 2) + (p % 5 === 0 ? " — long name, truncation test" : "");
    let last = 0;
    for (let k = 1; k <= 20; k++) {
      const idx = (p - 1) * 20 + k;
      const r = rnd();
      const status = r < 0.4 ? "active" : r < 0.85 ? "completed" : "failed";
      const created = now - (ri(0, 21) * 86400 + ri(0, 86399)) * 1000;
      const updated = created + ri(0, 72 * 3600) * 1000;
      last = Math.max(last, updated);
      jobs.push({
        id6: "scale-" + pad(idx, 4),
        task: pick(SCALE_VERB) + " " + pick(SCALE_NOUN),
        status,
        work_type: pick(WTYPE),
        updated_at: iso(updated),
        project: name,
      });
    }
    projects.push({ id: name, name, kind: "project", archived: false, delivered: false, job_count: 20, last_activity: iso(last), members: [{ username: "admin", role: "owner" }] });
  }
  // 10 mutual swarms × 5 jobs (approved testing set)
  for (let p = 1; p <= 10; p++) {
    const name = "Mutual swarm " + pad(p, 2);
    let last = 0;
    for (let k = 1; k <= 5; k++) {
      const idx = 1000 + (p - 1) * 5 + k;
      const r = rnd();
      const status = r < 0.4 ? "active" : r < 0.85 ? "completed" : "failed";
      const created = now - (ri(0, 21) * 86400 + ri(0, 86399)) * 1000;
      const updated = created + ri(0, 72 * 3600) * 1000;
      last = Math.max(last, updated);
      jobs.push({
        id6: "scalem-" + pad(idx, 4),
        task: pick(SCALE_VERB) + " " + pick(SCALE_NOUN),
        status,
        work_type: pick(WTYPE),
        updated_at: iso(updated),
        project: name,
      });
    }
    projects.push({ id: name, name, kind: "mutual", archived: false, delivered: false, job_count: 5, last_activity: iso(last), members: [{ username: "admin", role: "owner" }] });
  }
  return { projects, jobs };
}

function loadScript(src: string, isLoaded: (w: any) => boolean): Promise<void> {
  return new Promise((resolve, reject) => {
    if (isLoaded(window as any)) return resolve();
    const s = document.createElement("script");
    s.src = src;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error("failed to load " + src));
    document.head.appendChild(s);
  });
}

export function GridCardsShell() {
  const { jobs, projects: rows, me, refresh } = useShell();
  const [ready, setReady] = useState(false);
  const [bootErr, setBootErr] = useState("");
  const [projectDetail, setProjectDetail] = useState<string | null>(null); // project name → SwarmCard modal
  const [mutual, setMutual] = useState<string | null>(null); // mutual name → MutualCard modal
  const [move, setMove] = useState<{ job: MoveJobRef; anchor: MoveAnchor } | null>(null); // shared move menu (D5)
  // project actions (phase 7): the bucket's "more" button — deliver / archive /
  // restore. Rendered by the shared React ProjectMenu (MoveMenu pattern).
  const [projMenu, setProjMenu] = useState<(ProjectMenuRef & { anchor: MoveAnchor }) | null>(null);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const meRef = useRef(me);
  meRef.current = me;
  const jobsRef = useRef(jobs);
  jobsRef.current = jobs;
  const rowsRef = useRef(rows);
  rowsRef.current = rows;
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;
  const lastSeedRef = useRef("");
  const kindRef = useRef<Record<string, string>>({});
  const bootedRef = useRef(false);

  // ?scale=1 preview (approved 50×20 scaling test) — read once at boot
  const scaleRef = useRef(false);
  if (typeof window !== "undefined" && !bootedRef.current) {
    scaleRef.current = new URLSearchParams(window.location.search).get("scale") === "1";
  }

  /** live data → engine seed shape (mirrors the mockup's DEV_DATA). */
  const buildSeed = useCallback(async () => {
    const jobs = jobsRef.current;
    const rows = rowsRef.current;
    const projects = rows.map((p) => ({
      id: p.name,
      name: p.name,
      kind: p.kind,
      archived: !!p.archived,
      delivered: !!p.delivered,
      job_count: p.job_count,
      last_activity: p.updated_at || p.created_at,
      members: p.members || [], // shared-with pips on the bucket header (phase 7)
    }));
    const allJobs = jobs.map((j) => ({
      id6: j.id,
      task: j.task,
      status: j.status,
      work_type: j.work_type,
      updated_at: j.updated_at,
      project: j.project,
    }));
    let projectsOut = projects;
    let jobsOut = allJobs;
    if (scaleRef.current) {
      const fake = makeScaleData();
      projectsOut = projects.concat(fake.projects);
      jobsOut = allJobs.concat(fake.jobs);
    }
    kindRef.current = {};
    for (const p of projectsOut) kindRef.current[p.name] = p.kind;
    return {
      rollups: {
        projects_active: projectsOut.filter((p: any) => !p.archived && !p.delivered).length,
        projects_delivered: projectsOut.filter((p: any) => p.delivered).length,
        projects_archived: projectsOut.filter((p: any) => p.archived).length,
        jobs_unsorted: jobsOut.filter((j: any) => !j.project).length,
      },
      projects: projectsOut,
      jobs: jobsOut,
    };
  }, []);

  /* ── the LIVE BRIDGE — window.GridBridge (the engine's action sites call it) ──
     readOnly = view-as (AppShell banner: "Every write is refused (403)").
     refresh = re-fetch shell data, then re-seed the engine (setDataset keeps
     board / pins / groups / collapse state). */
  const bridge = useRef<any>(null);
  if (!bridge.current) {
    bridge.current = {
      get readOnly() {
        return !!meRef.current?.viewing_as;
      },
      refresh: async () => {
        await refreshRef.current(); // AppShell.load — jobs/projects/me from the API
        const seed = await buildSeed();
        const s = JSON.stringify(seed);
        if (s !== lastSeedRef.current) {
          lastSeedRef.current = s;
          window.GridCards?.setDataset(seed);
        }
      },
      moveJob: (id: string, project: string) => api.moveJob(id, project || ""), // "" → unsorted (server rule)
      /** Shared move menu (D5, phase 4): the engine's move button (minicards +
          dock) calls this with the job id + anchor rect; the shell renders the
          shared React menu (web/components/move/MoveMenu.tsx). One menu + Undo
          toast on every card surface. */
      openMoveMenu: (id6: string, rect: any) => {
        const j = jobsRef.current.find((x: Job) => x.id === id6);
        if (!j) {
          window.GridCards?.toast("job not found in this view", "x");
          return;
        }
        setMove({
          job: { id: j.id, task: j.task, project: j.project || null },
          anchor: rect || { left: 0, right: 0, top: 0, bottom: 0 },
        });
      },
      /** Seed jobs for a mutual (MutualCard fallback — ?scale=1 preview swarms have no server record). */
      mutualSeed: (name: string) => {
        try {
          const seed = JSON.parse(lastSeedRef.current || "null");
          const jobs = (seed?.jobs || []).filter((j: any) => j.project === name);
          return jobs.length
            ? jobs.map((j: any) => ({
                job_id: j.id6,
                task: j.task,
                status: j.status,
                work_type: j.work_type,
                updated_at: j.updated_at,
                shared_with: [],
              }))
            : null;
        } catch {
          return null;
        }
      },
      createProject: (name: string, goal: string) =>
        api.createProject({ name, kind: "project", goal }), // server: kind=project REQUIRES a goal
      openJob: (id: string) => window.open("/job/" + id, "_blank"), // existing job detail flow
      openProject: (name: string) => {
        const kind = kindRef.current[name] || "project";
        if (kind === "mutual") setMutual(name);
        else setProjectDetail(name);
      },
      /** Project actions (phase 7): the bucket "more" button (deliver / archive /
          restore). The shell renders the shared React ProjectMenu here; the
          engine only draws the button and forwards the anchor rect. */
      openProjectMenu: (name: string, rect: any) => {
        // Resolve from the live rows first, then the SEED the engine is actually
        // rendering — the ?scale=1 preview buckets exist only in the seed, and
        // their buttons must not be dead (actions on them 404 cleanly at the
        // API, which is the right behavior for a preview surface).
        let p: any = (rowsRef.current || []).find((x: any) => x.name === name);
        if (!p) {
          try {
            const seed = JSON.parse(lastSeedRef.current || "null");
            p = ((seed && seed.projects) || []).find((x: any) => x.name === name) || null;
          } catch {
            p = null;
          }
        }
        if (!p) {
          window.GridCards?.toast("project not found in this view", "x");
          return;
        }
        setProjMenu({
          name: p.name,
          board: p.delivered ? "delivered" : p.archived ? "archived" : "active",
          members: p.members || [],
          anchor: rect || { left: 0, right: 0, top: 0, bottom: 0 },
        });
      },
    };
  }

  async function rebuild() {
    const seed = await buildSeed();
    const s = JSON.stringify(seed);
    if (s === lastSeedRef.current) return;
    lastSeedRef.current = s;
    window.GridCards?.setDataset(seed);
  }

  /* ── boot (once per mount) ── */
  useEffect(() => {
    if (bootedRef.current) return;
    bootedRef.current = true;
    let cancelled = false;
    (async () => {
      try {
        await loadScript("/grid-cards/icons.js", (w) => !!w.dokIcon);
        await loadScript("/grid-cards/core.js", (w) => !!w.GridCards);
        if (cancelled) return;
        window.GridBridge = bridge.current;
        const seed = await buildSeed();
        if (cancelled) return;
        lastSeedRef.current = JSON.stringify(seed);
        const root = rootRef.current;
        if (!root) return;
        window.GridCards.init({ root, seed });
        setReady(true);
      } catch (e: any) {
        if (!cancelled) setBootErr(e?.message || String(e));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [buildSeed]);

  /* ── live refresh: shell data (socket ticks) changed → re-seed if the
     fingerprint of what the engine shows actually changed ── */
  const jobsFp = useMemo(
    () => jobs.map((j) => j.id + ":" + j.status + ":" + (j.project || "")).join("|"),
    [jobs],
  );
  const rowsFp = useMemo(
    () =>
      rows
        .map((p) => p.name + ":" + p.kind + (p.archived ? "a" : "") + (p.delivered ? "d" : "") + ":" + p.job_count)
        .join("|"),
    [rows],
  );
  useEffect(() => {
    if (!ready) return;
    let cancelled = false;
    (async () => {
      try {
        await rebuild();
      } catch {
        /* transient — the next tick retries */
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobsFp, rowsFp, ready]);

  /* jobs for the existing project detail window (SwarmCard) */
  const jobsForProject = useCallback((name: string): Job[] => {
    return jobsRef.current.filter((j) => j.project === name);
  }, []);

  /* destinations for the shared move menu (D5): ACTIVE projects + mutuals
     (mutuals first, ⇌ tag), own project excluded; archived/delivered never
     offered (server-locked) — the rule the retired engine menu had */
  const moveDests = useCallback((jobProj: string | null): MoveDest[] => {
    return (rowsRef.current || [])
      .filter((p: any) => !p.archived && !p.delivered && p.name !== jobProj)
      .map((p: any) => ({ name: p.name, kind: (p.kind === "mutual" ? "mutual" : "project") as "project" | "mutual" }))
      .sort((a: MoveDest, b: MoveDest) =>
        a.kind === b.kind ? a.name.localeCompare(b.name) : a.kind === "mutual" ? -1 : 1,
      );
  }, []);

  return (
    <div className="h-full w-full">
      <link rel="stylesheet" href="/grid-cards/core.css" />
      {/* engine root — STATIC on every React render; the engine owns this DOM */}
      <div id="gcroot" ref={rootRef} className="h-full w-full" />

      {bootErr && (
        <div className="m-3 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
          The grid surface failed to load: {bootErr} — pick another surface in <b>Admin → Board &amp; display</b>.
        </div>
      )}

      {/* shared move menu (D5) — grid minicards + the incoming dock both land
          here via GridBridge.openMoveMenu (the engine only draws the button) */}
      {move && (
        <MoveMenu
          job={move.job}
          destinations={moveDests(move.job.project)}
          anchor={move.anchor}
          onMove={(id, p) => api.moveJob(id, p || "")}
          onCreate={(n, g) => api.createProject({ name: n, kind: "project", goal: g })}
          onRefresh={() => bridge.current.refresh()}
          onClose={() => setMove(null)}
        />
      )}

      {/* project actions (phase 7) — deliver / archive / restore per bucket;
          shared toast + Undo (deliver->restore, archive->unarchive) */}
      {projMenu && (
        <ProjectMenu
          proj={projMenu}
          anchor={projMenu.anchor}
          onDeliver={() => api.deliverProject(projMenu.name)}
          onArchive={() => api.archiveProject(projMenu.name)}
          onUndeliver={() => api.restoreProject(projMenu.name, "restored from the grid")}
          onUnarchive={() => api.unarchiveProject(projMenu.name)}
          onRefresh={() => bridge.current.refresh()}
          onClose={() => setProjMenu(null)}
        />
      )}

      {/* regular project → the EXISTING detail window (goal · work types · jobs · reports) */}
      {projectDetail && (
        <SwarmCard
          name={projectDetail}
          jobs={jobsForProject(projectDetail)}
          onClose={() => setProjectDetail(null)}
          onOpenJob={(id: string) => window.open("/job/" + id, "_blank")}
          onToast={(m: string) => {
            window.GridCards?.toast(m);
          }}
        />
      )}

      {/* mutual swarm → jobs + "Shared to" (the approved rule; the card link
          flashes the target project's bucket back on this grid) */}
      {mutual && (
        <MutualCard
          name={mutual}
          onClose={() => setMutual(null)}
          onOpenJob={(id: string) => window.open("/job/" + id, "_blank")}
          onShowCard={(n: string) => {
            setMutual(null);
            try {
              window.GridCards?.flashProject(n);
            } catch {
              /* engine not up — nothing to flash */
            }
          }}
        />
      )}
    </div>
  );
}
