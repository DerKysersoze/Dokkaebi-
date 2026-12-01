"use client";

/**
 * Reporting area (docs/reporting-area-plan.md §6) — the dedicated surface,
 * separate from the board (approved mockup: docs/mockups/reporting-area/).
 *
 *  · LEFT  — projects & work (shell data; the slim cards, mockup-style).
 *  · RIGHT — the Report feed: the new append-only store, per-project, with
 *    live in-flight entries (decision 2) and flash + toast on arrival.
 *  · WINDOW — "AI summary report": user-selected timeframe (1 h … all-time),
 *    locked standard template, the delegation chain, an async Start that
 *    never blocks (the feed updates live).
 *  · "view full record ↗" — the archived ludicrous record, rendered by the
 *    existing report template (web/public/report) in a drawer (swarm idiom).
 *
 * The producing job of every entry is surface-scoped (`surface="reporting"`)
 * — hidden from the work board / rail / search (one filter point), fully
 * auditable via the job detail view. The board list never carries it, so the
 * in-flight job state is fetched by id (`api.job` — deliberately unfiltered).
 *
 * Live: the page owns a WS tick (useLive) and re-pulls the feed on each tick —
 * the shell keeps its own socket for the board data (multiple sockets is the
 * existing pattern; the debounce is 400 ms in useLive).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import type { ProjectSummary, ReportFeedEntry } from "../../lib/api";
import { api, token, setToken } from "../../lib/api";
import { STATUS, ago, useLive } from "../../components/ui";
import { useShell } from "../../components/AppShell";
import { UserCluster } from "../../components/UserCluster";
import { Login } from "../../components/board/Login";
import { ReportFeed } from "../../components/reporting/ReportFeed";
import { ReportWindow } from "../../components/reporting/ReportWindow";
import { ReportPDF, ReportPDFHandle } from "../../components/report/ReportPDF";
import { TONE_BADGE, WORKFLOW_META } from "../../lib/workflows";

const PREF_KEY = "dokkaebi_reporting_project"; // last-used project (convenience, not truth)
const MAX_CARDS = 8; // slim-card cap per project — the board holds the rest

export default function Reporting() {
  const { me, jobs, projects, err: shellErr, ready } = useShell();

  // ── state ────────────────────────────────────────────────────────────
  const [proj, setProj] = useState<string | null>(null); // the feed's project (null = unchosen)
  const [feed, setFeed] = useState<ReportFeedEntry[] | null>(null);
  const [feedErr, setFeedErr] = useState("");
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
  useEffect(() => {
    setPdfReady(false);
  }, [record?.id]);

  useEffect(() => setClient(true), []);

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
            pushToast("summary fed to the dashboard ✓");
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

  // Live — the WS tick re-pulls the feed (and the in-flight job state follows
  // inside ReportFeed). The shell refreshes the board data in parallel.
  const tick = useCallback(() => loadFeed(projRef.current), [loadFeed]);
  useLive(tick, client && !!token()); // the shell gates its socket the same way

  // ── actions ──────────────────────────────────────────────────────────
  function chooseProject(name: string) {
    setProj(name);
    if (typeof localStorage !== "undefined") localStorage.setItem(PREF_KEY, name);
  }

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

  return (
    <div className="min-h-screen bg-zinc-950">
      {/* ── top bar (the mockup: brand · crumb · surface tag · live · board →) ── */}
      <header className="sticky top-0 z-20 border-b border-zinc-800/75 bg-zinc-950/85 backdrop-blur">
        <div className="mx-auto flex max-w-[1240px] items-center gap-3 px-4 py-2.5">
          <img src="/dokkaebi-logo.png" alt="DOKKAEBI" className="h-8 w-auto" />
          <span className="text-[11.5px] text-zinc-600">
            / <b className="font-semibold text-zinc-300">Reporting</b>
          </span>
          <span className="hidden rounded-md border border-cyan-400/40 bg-cyan-400/10 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-cyan-300 sm:inline">
            dedicated surface · separate from the board
          </span>
          <div className="ml-auto flex items-center gap-3 text-xs text-zinc-400">
            <span className="hidden items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-semibold text-emerald-300 sm:inline-flex">
              <span className="h-[7px] w-[7px] animate-pulse rounded-full bg-emerald-400" />
              live
            </span>
            <UserCluster me={me} />
            <Link
              href="/"
              title="back to the work board"
              className="rounded-lg border border-zinc-800 bg-zinc-950/70 px-3 py-1.5 text-[12.5px] font-semibold text-zinc-300 hover:border-zinc-600 hover:text-zinc-100"
            >
              board →
            </Link>
          </div>
        </div>
      </header>

      {/* ── dashboard: left projects & work · right the report feed ── */}
      <div className="mx-auto grid max-w-[1240px] grid-cols-1 items-start gap-5.5 px-4 pb-24 pt-5 lg:grid-cols-[minmax(0,1.5fr)_minmax(340px,1fr)]">
        {/* LEFT — projects & work */}
        <section>
          <div className="mb-3 flex flex-wrap items-center gap-2.5">
            <h2 className="text-[15px] font-bold text-zinc-100">Projects &amp; work</h2>
            <span className="text-[12px] text-zinc-600">per-project reporting · no per-card digest</span>
            <button
              onClick={() => setWinOpen(true)}
              className="ml-auto rounded-lg border border-cyan-400/50 bg-gradient-to-b from-cyan-800 to-cyan-700 px-3.5 py-2 text-[12.5px] font-semibold text-cyan-50 shadow-[0_4px_18px_rgba(34,211,238,.18)] hover:brightness-110"
            >
              ✦&nbsp; AI summary report
            </button>
          </div>

          {!projects.length && ready && (
            <div className="rounded-xl border border-dashed border-zinc-800 p-5 text-center text-[12px] text-zinc-600">
              no projects yet — create one on the board, then summarize it here.
            </div>
          )}

          {ordered.map((p) => {
            const pj = jobsByProject[p.name] || [];
            const shown = pj.slice(0, MAX_CARDS);
            const owner = p.members.find((x) => x.role === "owner")?.username;
            const others = p.members.filter((x) => x.role !== "owner");
            return (
              <div key={p.name} className="mb-4 overflow-hidden rounded-xl border border-zinc-800 bg-zinc-900/55">
                {/* project head — bubble · name · goal · count · pips */}
                <div className="flex flex-wrap items-center gap-2.5 border-b border-zinc-800/75 bg-zinc-950/40 px-3.5 py-2.5">
                  <div className="flex items-center gap-2 text-[13.5px] font-semibold text-zinc-100">
                    <span className="flex h-[22px] w-[22px] items-center justify-center rounded-full border border-cyan-400/40 bg-[radial-gradient(circle_at_30%_25%,#164e63,#0a0a0c)] text-[11px] font-bold text-cyan-100">
                      {(p.name[0] || "?").toUpperCase()}
                    </span>
                    {p.name}
                    {(p.archived || p.delivered) && (
                      <span className="rounded-md border border-zinc-700 bg-zinc-900 px-1.5 py-px text-[9.5px] font-bold uppercase tracking-wide text-zinc-500">
                        {p.delivered ? "delivered" : "archived"}
                      </span>
                    )}
                  </div>
                  {p.goal && <span className="max-w-[460px] truncate text-[11.5px] text-zinc-600">goal — {p.goal}</span>}
                  <div className="ml-auto flex items-center gap-2">
                    <span className="font-mono text-[10.5px] text-zinc-600">{p.job_count} job{p.job_count === 1 ? "" : "s"}</span>
                    {owner && (
                      <span
                        title={`${owner} · owner`}
                        className="flex h-[19px] w-[19px] items-center justify-center rounded-full border border-cyan-400/70 bg-zinc-950/70 text-[9.5px] font-bold uppercase text-cyan-100 shadow-[0_0_6px_rgba(34,211,238,.3)]"
                      >
                        {(owner[0] || "?").toUpperCase()}
                      </span>
                    )}
                    {others.slice(0, 3).map((x) => (
                      <span
                        key={x.username}
                        title={`${x.username} · member`}
                        className="flex h-[19px] w-[19px] items-center justify-center rounded-full border border-zinc-800 bg-zinc-950/70 text-[9.5px] font-bold uppercase text-zinc-400"
                      >
                        {(x.username[0] || "?").toUpperCase()}
                      </span>
                    ))}
                  </div>
                </div>

                {/* slim job cards (the mockup's card-job) — work jobs only;
                    surface-scoped reporting jobs are hidden from this list */}
                {shown.length ? (
                  <div className="grid grid-cols-1 gap-2.5 p-3.5 xl:grid-cols-2">
                    {shown.map((j) => {
                      const st = STATUS[j.status] || STATUS.paused;
                      const meta = WORKFLOW_META[j.work_type || "custom"] || WORKFLOW_META.custom;
                      return (
                        <Link
                          key={j.id}
                          href={`/job/${j.id}`}
                          className="flex flex-col gap-1.5 rounded-lg border border-zinc-800 bg-zinc-950/70 p-3 transition-all hover:-translate-y-px hover:border-zinc-600"
                        >
                          <div className="flex items-center gap-1.5">
                            <span className={`shrink-0 rounded-md border px-1.5 py-px text-[10px] font-bold ${TONE_BADGE[meta.tone] || TONE_BADGE.zinc}`}>
                              {meta.icon} {meta.label}
                            </span>
                            <span className="font-mono text-[10px] text-zinc-600">job·{j.id.slice(0, 8)}</span>
                          </div>
                          <div className="text-[12.5px] font-medium leading-snug text-zinc-100">{j.task}</div>
                          {j.facts && j.facts.length > 0 && (
                            <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-[10.5px] text-zinc-600">
                              {j.facts.slice(0, 3).map((f) => (
                                <span key={f.key}>
                                  {f.key} <b className="font-semibold text-zinc-500">{f.value}</b>
                                </span>
                              ))}
                            </div>
                          )}
                          <div className="mt-0.5 flex items-center gap-2 text-[10.5px] text-zinc-600">
                            <span className={`inline-flex items-center gap-1 font-semibold ${st.text}`}>
                              <span className={`h-1.5 w-1.5 rounded-full ${st.dot} ${j.status === "active" ? "animate-pulse" : ""}`} />
                              {j.status}
                            </span>
                            {j.progress_label && <span>{j.progress_label}</span>}
                            <span className="ml-auto">
                              {ago(j.updated_at)} · {j.agent?.name || "—"} · ${j.cost_usd ? j.cost_usd.toFixed(2) : "0.00"}
                            </span>
                          </div>
                        </Link>
                      );
                    })}
                  </div>
                ) : (
                  <div className="p-3.5 text-[11.5px] text-zinc-600">
                    no work jobs on this project yet — a summary needs at least one job in the range.
                  </div>
                )}
                {pj.length > MAX_CARDS && (
                  <div className="border-t border-zinc-800/75 px-3.5 py-2 text-[10.5px] text-zinc-600">
                    +{pj.length - MAX_CARDS} more — <Link href="/" className="text-cyan-300 hover:underline">see the board →</Link>
                  </div>
                )}
              </div>
            );
          })}
        </section>

        {/* RIGHT — the report feed (the new store) */}
        <aside className="lg:sticky lg:top-16">
          {project ? (
            <ReportFeed
              project={project}
              feed={feed}
              feedErr={feedErr}
              me={me}
              flashId={flashId}
              onViewRecord={openRecord}
              onRetry={() => setWinOpen(true)} // stalled → the report window (new request to retry)
            />
          ) : (
            <div className="rounded-xl border border-dashed border-zinc-800 p-4 text-[11.5px] text-zinc-600">
              pick a project to see its report feed.
            </div>
          )}
        </aside>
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
                🖨 print / PDF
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
