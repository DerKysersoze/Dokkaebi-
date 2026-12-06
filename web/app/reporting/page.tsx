"use client";

/**
 * Reporting area (docs/reporting-area-plan.md §6) — the dedicated surface,
 * separate from the board. Layout A "Feed-first" (docs/mockups/reporting-dashboard/
 * index.html, v3.6 — layout confirmed by the user 2026-12-06):
 *
 *  · CONTEXT BAR — a visible row of project tabs (the fix for the invisible
 *    scope, review finding P0 #1): one click re-scopes the feed + work section,
 *    and each tab shows its state at a glance (in progress / needs attention /
 *    N summaries / never summarized). Plus the two actions: "⤓ Raw report"
 *    (the ludicrous full record, all-time) and "✦ New AI summary".
 *  · WORK ON THIS PROJECT — a collapsible section of the selected project's job
 *    cards; a card expands in place to the in-depth run (facts, event timeline,
 *    tokens/cost/model/agent). Replaces the old "every project × 8 slim cards"
 *    wall (P0 #2 — board duplicates dominating this surface).
 *  · FEED-FIRST — the report feed is the hero main column (time-grouped:
 *    Today / This week / Earlier, hero-latest), not a 340px rail.
 *  · SNAPSHOT RAIL — the selected project's snapshot + the one-time "how
 *    reporting works" card (P1 #6 — jargon stated once).
 *
 * The producing job of every entry is surface-scoped (`surface="reporting"`) —
 * hidden from the work board / rail / search, fully auditable via the job view.
 * Live: the page owns a WS tick (useLive) and re-pulls the selected feed on each
 * tick; the context-bar tabs re-pull when the project set changes.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ProjectSummary, ReportFeedEntry } from "../../lib/api";
import { api, token, setToken } from "../../lib/api";
import { useLive } from "../../components/ui";
import { useShell } from "../../components/AppShell";
import { SurfaceBar } from "../../components/chrome/SurfaceBar";
import { Login } from "../../components/board/Login";
import { Icon } from "../../components/chrome/icons";
import { ReportFeed } from "../../components/reporting/ReportFeed";
import { ProjectTabs } from "../../components/reporting/ProjectTabs";
import { WorkSection } from "../../components/reporting/WorkSection";
import { SnapshotRail } from "../../components/reporting/SnapshotRail";
import { ReportWindow } from "../../components/reporting/ReportWindow";
import { ReportPDF, ReportPDFHandle } from "../../components/report/ReportPDF";

const PREF_KEY = "dokkaebi_reporting_project"; // last-used project (convenience, not truth)

export default function Reporting() {
  const { me, jobs, projects, folderF, setFolderF, err: shellErr, ready } = useShell();

  // ── state ────────────────────────────────────────────────────────────
  const [proj, setProj] = useState<string | null>(null); // the feed's project (null = unchosen)
  const [feed, setFeed] = useState<ReportFeedEntry[] | null>(null);
  const [feedErr, setFeedErr] = useState("");
  const [feedsByProject, setFeedsByProject] = useState<Record<string, ReportFeedEntry[]>>({}); // tab status
  const [winOpen, setWinOpen] = useState(false);
  const [flashId, setFlashId] = useState<string | null>(null);
  const [toasts, setToasts] = useState<{ id: number; msg: string; err?: boolean }[]>([]);
  const [record, setRecord] = useState<ProjectSummary | null>(null); // full-record drawer
  const [recordBusy, setRecordBusy] = useState(false);
  const [recordErr, setRecordErr] = useState("");
  const [client, setClient] = useState(false);
  const [pdfReady, setPdfReady] = useState(false);

  const projRef = useRef<string | null>(null);
  projRef.current = proj;
  const prevStates = useRef<Record<string, string>>({});
  const toastSeq = useRef(0);
  const pdfRef = useRef<ReportPDFHandle>(null);
  const ctxRef = useRef<HTMLDivElement>(null);
  const projectsRef = useRef(projects);
  projectsRef.current = projects;

  useEffect(() => {
    setPdfReady(false);
  }, [record?.id]);

  useEffect(() => setClient(true), []);

  // Sticky offsets — the context bar sits flush under the shell's SurfaceBar
  // (--sbh), and the snapshot rail sits under the context bar (--ctxh). Measured
  // so the offsets track the real chrome instead of hard-coded pixels.
  useEffect(() => {
    const publish = () => {
      const sb = document.getElementById("surface-bar-slot");
      const sbh = sb ? sb.getBoundingClientRect().height : 0;
      document.documentElement.style.setProperty("--sbh", (sbh || 64) + "px");
      const h = ctxRef.current ? ctxRef.current.getBoundingClientRect().height : 0;
      document.documentElement.style.setProperty("--ctxh", (h || 0) + "px");
    };
    publish();
    const t = setTimeout(publish, 350); // after the SurfaceBar portal settles
    window.addEventListener("resize", publish);
    return () => {
      window.removeEventListener("resize", publish);
      clearTimeout(t);
    };
  }, []);

  const project = projects.find((p) => p.name === proj) || null;

  // ── toasts (the mockup's bottom toast) ───────────────────────────────
  function pushToast(msg: string, e?: boolean) {
    const id = ++toastSeq.current;
    setToasts((t) => [...t, { id, msg, err: e }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 3000);
  }

  // ── feed (per-project, append-only) + the live in-flight → fed flip ──
  const loadFeed = useCallback((name: string | null) => {
    if (!name) {
      setFeed([]);
      prevStates.current = {};
      return;
    }
    api
      .reportFeed(name, 50)
      .then((r) => {
        // decision 2, live: an in-flight entry that turned `fed` "arrives" —
        // flash the entry + toast (the mockup's choreography)
        const prev = prevStates.current;
        const now: Record<string, string> = {};
        for (const e of r.feed) now[e.id] = e.state;
        for (const [id, st] of Object.entries(prev)) {
          if ((st === "requested" || st === "in_progress") && now[id] === "fed") {
            setFlashId(id);
            setTimeout(() => setFlashId((cur) => (cur === id ? null : cur)), 1400);
            pushToast("summary ready ✓");
          }
        }
        prevStates.current = now;
        setFeed(r.feed);
        setFeedErr("");
      })
      .catch((e) => {
        if (e.auth) return setToken(null);
        setFeedErr(e.message || String(e));
        setFeed([]);
      });
  }, []);

  // Default project: the last-used one (localStorage), else the biggest project.
  useEffect(() => {
    if (proj || !projects.length) return;
    // Deep link (job context column → "project Reports"): ?project=<name> wins
    // over the saved convenience pref.
    const fromUrl =
      (typeof window !== "undefined" && new URLSearchParams(window.location.search).get("project")) || "";
    if (fromUrl && projects.some((p) => p.name === fromUrl)) {
      localStorage.setItem(PREF_KEY, fromUrl);
      setFolderF(fromUrl); // rail highlight follows the deep-linked project
      return setProj(fromUrl);
    }
    const saved = (typeof localStorage !== "undefined" && localStorage.getItem(PREF_KEY)) || "";
    if (saved && projects.some((p) => p.name === saved)) return setProj(saved);
    const biggest = [...projects].sort((a, b) => b.job_count - a.job_count || b.updated_at.localeCompare(a.updated_at))[0];
    setProj(biggest ? biggest.name : null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projects, proj]);

  // Re-pull the feed when the scoped project changes.
  useEffect(() => {
    loadFeed(proj);
  }, [proj, loadFeed]);

  // Context-bar tab status — every project's feed, pulled when the project SET
  // changes (not on every WS tick, so it stays cheap). The selected project's
  // feed is always live (loadFeed above); the others refresh on navigation.
  const projKey = useMemo(() => projects.map((p) => p.name).sort().join("|"), [projects]);
  useEffect(() => {
    if (!token()) return;
    const ps = projectsRef.current;
    if (!ps.length) return;
    let live = true;
    (async () => {
      const results = await Promise.all(
        ps.map(async (p) => {
          try {
            return [p.name, (await api.reportFeed(p.name, 50)).feed] as const;
          } catch {
            return [p.name, [] as ReportFeedEntry[]] as const;
          }
        }),
      );
      if (live) setFeedsByProject(Object.fromEntries(results));
    })();
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projKey]);

  // Live — the WS tick re-pulls the selected feed (and the in-flight job state
  // follows inside ReportFeed). The shell refreshes the board data in parallel.
  const tick = useCallback(() => loadFeed(projRef.current), [loadFeed]);
  useLive(tick, client && !!token()); // the shell gates its socket the same way

  // ── actions ──────────────────────────────────────────────────────────
  function chooseProject(name: string) {
    setProj(name);
    setFolderF(name); // the containers-rail highlight follows (mockup highlightTree parity)
    if (typeof localStorage !== "undefined") localStorage.setItem(PREF_KEY, name);
  }

  // The containers rail (Sidebar) is the selection control on this surface
  // (mockup folderSelect): a project-row click scopes the feed in place —
  // AppShell keeps us on /reporting, so we react here via folderF.
  // "all" (the root row) means no scope; unknown folders are ignored.
  useEffect(() => {
    if (folderF && folderF !== "all" && projects.some((p) => p.name === folderF)) setProj(folderF);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [folderF]);

  function onStarted(name: string, r: ReportFeedEntry & { job_id: string }) {
    // the request is live: scope the feed to the project, pull it at once —
    // the in-flight entry is already at the top (Start never blocked)
    chooseProject(name);
    loadFeed(name);
    pushToast(`request sent — your MCP agent will feed the summary back (session job·${(r.job_id || "").slice(0, 8)})`);
  }

  function openRecord(e: ReportFeedEntry) {
    if (!project || !e.source_report_id) return;
    setRecord(null);
    setRecordErr("");
    setRecordBusy(true);
    api
      .summaryGet(project.name, e.source_report_id)
      .then((s) => setRecord(s))
      .catch((err) => setRecordErr(err.message || String(err)))
      .finally(() => setRecordBusy(false));
  }

  // "⤓ Raw report" — the project's full record (the current 'ludicrous' report
  // detail), all-time. Sources the newest archived summary via the summaries
  // list; if there is none yet, says so (a summary needs at least one job).
  function openRawRecord() {
    if (!project) return;
    setRecord(null);
    setRecordErr("");
    setRecordBusy(true);
    api
      .summaries(project.name, 20)
      .then((r) => {
        const list = r.summaries || [];
        if (!list.length) throw new Error("no record yet — run an AI summary for this project first");
        const best = list.find((s) => s.level === "ludicrous") || list[0];
        return api.summaryGet(project.name, best.id);
      })
      .then((s) => setRecord(s))
      .catch((err) => setRecordErr(err.message || String(err)))
      .finally(() => setRecordBusy(false));
  }

  // Job deep-links for the report template (short id → full UUID — a superset
  // of the project's own jobs, so shared-in jobs in the record link too).
  const jobLinks = useMemo(() => {
    const m: Record<string, string> = {};
    for (const j of jobs) m[j.id.slice(0, 8)] = j.id;
    return m;
  }, [jobs]);

  // Projects: active first (archived/delivered boards last), newest activity first.
  const ordered = useMemo(
    () =>
      [...projects].sort((a, b) => {
        const la = a.archived || a.delivered ? 1 : 0;
        const lb = b.archived || b.delivered ? 1 : 0;
        return la - lb || b.updated_at.localeCompare(a.updated_at);
      }),
    [projects],
  );

  const jobsByProject = useMemo(() => {
    const m: Record<string, typeof jobs> = {};
    for (const j of jobs) {
      if (!j.project) continue;
      (m[j.project] ||= []).push(j);
    }
    for (const k of Object.keys(m)) m[k].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
    return m;
  }, [jobs]);

  // ── render guards (the board page's hydration-safe pattern) ──────────
  if (!client) return null;
  if (!token()) return <Login />;
  if (shellErr && !projects.length)
    return <div className="m-6 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-300">{shellErr}</div>;

  const projectJobs = project ? jobsByProject[project.name] || [] : [];

  return (
    <div className="min-h-screen bg-zinc-950">
      {/* ── Unified surface bar (nav-unification phase 1) — Board is one
          click on the app rail; MCP tokens / admin / log off live there too ── */}
      <SurfaceBar title="Reports" />

      {/* ── project context bar — the visible scope (P0 #1). Sits flush under
          the SurfaceBar (--sbh); the snapshot rail sticks below it (--ctxh). ── */}
      <div
        ref={ctxRef}
        className="sticky z-20 border-b border-zinc-800/75 bg-zinc-950/90 backdrop-blur"
        style={{ top: "var(--sbh, 4rem)" }}
      >
        <div className="mx-auto flex max-w-[1240px] items-center gap-2.5 px-4 py-2">
          <ProjectTabs projects={ordered} selected={proj} feedsByProject={feedsByProject} onSelect={chooseProject} />
          <span className="min-w-0 flex-1" aria-hidden />
          <button
            onClick={openRawRecord}
            title="the full record (ludicrous) for this project, all-time — every job, every event"
            className="flex flex-none items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900/60 px-3 py-1.5 text-[12px] font-semibold text-zinc-300 transition-colors hover:border-zinc-500 hover:text-zinc-100"
          >
            <Icon name="download" size={13} /> Raw report
          </button>
          <button
            onClick={() => setWinOpen(true)}
            className="flex flex-none items-center gap-1.5 rounded-lg border border-cyan-400/50 bg-gradient-to-b from-cyan-800 to-cyan-700 px-3.5 py-1.5 text-[12.5px] font-semibold text-cyan-50 shadow-[0_4px_18px_rgba(34,211,238,.18)] hover:brightness-110"
          >
            <Icon name="sparkles" size={13} /> New AI summary
          </button>
        </div>
      </div>

      {/* ── layout A: work section · feed-first main · snapshot rail ── */}
      <div className="mx-auto max-w-[1240px] px-4 pb-24 pt-4">
        <WorkSection project={project} jobs={projectJobs} />

        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_292px]">
          {/* MAIN — the report feed is the hero (P0 #2) */}
          <main className="min-w-0">
            {project ? (
              <ReportFeed
                project={project}
                feed={feed}
                feedErr={feedErr}
                me={me}
                flashId={flashId}
                onViewRecord={openRecord}
                onRetry={() => setWinOpen(true)} // stalled → the report window (new request to retry)
                onCta={() => setWinOpen(true)}
              />
            ) : (
              <div className="rounded-xl border border-dashed border-zinc-800 p-4 text-[11.5px] text-zinc-600">
                pick a project above to see its report feed.
              </div>
            )}
          </main>

          {/* RAIL — project snapshot + the one-time "how reporting works" */}
          <aside
            className="flex flex-col gap-3 lg:sticky"
            style={{ top: "calc(var(--sbh, 4rem) + var(--ctxh, 0px))" }}
          >
            <SnapshotRail project={project} jobs={projectJobs} feed={feed || []} />
          </aside>
        </div>
      </div>

      {/* ── the window (async Start — never blocks) ── */}
      {winOpen && (
        <ReportWindow
          projects={ordered}
          defaultProject={project?.name || ""}
          onClose={() => setWinOpen(false)}
          onStarted={(name, r) => onStarted(name, r)}
        />
      )}

      {/* ── full record — the archived ludicrous record (swarm drawer idiom) ── */}
      {record && project && (
        <aside className="fixed bottom-0 right-0 top-0 z-[60] flex w-[400px] flex-col border-l border-zinc-800 bg-zinc-950">
          <div className="flex items-center justify-between border-b border-zinc-800 p-3">
            <div>
              <div className="text-[13.5px] font-medium">Full record — {project.name}</div>
              <div className="mt-0.5 text-[10.5px] text-zinc-500">
                {record.level} · {record.window} · model {record.model} · {record.job_count} job(s) · by {record.created_by}
              </div>
            </div>
            <button
              className="rounded border border-zinc-700 px-2 py-0.5 text-[11px] text-zinc-400 hover:text-zinc-200"
              onClick={() => {
                setRecord(null);
                setRecordErr("");
              }}
            >
              ✕ close
            </button>
          </div>
          <div className="flex-1 overflow-y-auto p-3.5">
            <ReportPDF key={record.id} ref={pdfRef} report={record} project={project.name} jobLinks={jobLinks} onReady={() => setPdfReady(true)} />
            <div className="mt-2 flex gap-1.5">
              <button
                disabled={!pdfReady}
                title={pdfReady ? "Print the record (A4) — or Save as PDF" : "rendering…"}
                className="rounded-md border border-zinc-600 px-2 py-0.5 text-[10.5px] text-zinc-300 hover:border-cyan-400/60 hover:text-cyan-200 disabled:cursor-not-allowed disabled:opacity-45"
                onClick={() => pdfRef.current?.print()}
              >
                <span className="inline-flex items-center gap-1.5"><Icon name="print" size={12} /> print / PDF</span>
              </button>
            </div>
          </div>
        </aside>
      )}
      {recordBusy && (
        <div className="fixed inset-0 z-[60] grid place-items-center bg-black/62">
          <div className="rounded-xl border border-zinc-800 bg-zinc-950 px-5 py-3 text-[12.5px] text-zinc-400">loading the full record…</div>
        </div>
      )}
      {recordErr && (
        <div className="fixed bottom-20 left-1/2 z-[80] -translate-x-1/2 rounded-lg border border-rose-500/40 bg-zinc-950 px-4 py-2 text-[12px] text-rose-300">
          {recordErr}
        </div>
      )}

      {/* ── toasts (the mockup's bottom toast) ── */}
      <div className="pointer-events-none fixed bottom-[26px] left-1/2 z-[80] flex -translate-x-1/2 flex-col items-center gap-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`flex items-center gap-2 rounded-[10px] border px-4 py-2.5 text-[12.5px] shadow-[0_12px_40px_rgba(0,0,0,.5)] ${
              t.err
                ? "border-rose-500/40 bg-[#160e12] text-rose-200"
                : "border-cyan-400/40 bg-[#0e1116] text-cyan-50"
            }`}
          >
            <span className={`h-2 w-2 rounded-full ${t.err ? "bg-rose-400" : "bg-emerald-400"}`} />
            {t.msg}
          </div>
        ))}
      </div>
    </div>
  );
}