"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { api, token, setToken, AskResult, Job, SearchRow } from "../lib/api";
import { STATUS, WorkflowBadge, ago } from "../components/ui";
import { useShell } from "../components/AppShell";
import { Seg, SurfaceBar, type SurfaceOpt } from "../components/chrome/SurfaceBar";
import { WORKFLOW_META } from "../lib/workflows";
import { Login } from "../components/board/Login";
import { ChatSessions } from "../components/board/ChatSessions";
import { JobCard } from "../components/job/JobCard";
import { GridCardsShell } from "../components/grid/GridCardsShell";
import { MoveMenu, type MoveAnchor, type MoveDest } from "../components/move/MoveMenu";

const FILTERS = [
  { id: "all", label: "all" },
  { id: "active", label: "active" },
  { id: "handoff", label: "handoff" },
  { id: "completed", label: "completed" },
  { id: "failed", label: "failed" },
];

export default function Board() {
  // Shared data + the rail + the swarm/board surface pref live in <AppShell>
  // (layout.tsx) — board filters and search/ask stay local.
  const { me, jobs, sessions, folders, folderF, setFolderF, view, setView, err, projects, refresh } = useShell();
  const [filter, setFilter] = useState("all");
  const [agentF, setAgentF] = useState("");
  const [q, setQ] = useState("");
  const [results, setResults] = useState<SearchRow[] | null>(null);
  const [askQ, setAskQ] = useState("");
  const [askBusy, setAskBusy] = useState(false);
  const [askRes, setAskRes] = useState<AskResult | null>(null);
  const [typeF, setTypeF] = useState(""); // workflow filter (P6)
  const [groupBy, setGroupBy] = useState("none"); // none | workflow
  const [move, setMove] = useState<{ job: Job; anchor: MoveAnchor } | null>(null); // shared move menu (D5)
  // surface — grid (default, the approved nav-unification bucket/minicard grid) |
  // board (classic). The legacy swarm/graph surfaces are retired (phase 7).
  // — lives in the shell (AppShell): it also hides the containers rail in the
  // full-bleed surface. Switching lives in Admin → Board & display.
  const [actErr, setActErr] = useState(""); // page-level errors (search/ask); data errors live in the shell
  // Board & display are USER-LEVEL settings (You → Admin console):
  // chat-session cards visibility/count, default status filter, workflow grouping.
  const [stripPrefs, setStripPrefs] = useState<{ visible: boolean; limit: number } | null>(null);
  useEffect(() => {
    api
      .mySettings()
      .then((r) => {
        const byKey: Record<string, any> = {};
        for (const s of r.settings) byKey[s.key] = s.value;
        setStripPrefs({
          visible: byKey.sessions_strip_visible !== false,
          limit: Math.min(Math.max(Number(byKey.sessions_strip_limit) || 4, 1), 20),
        });
        const f = String(byKey.board_default_filter ?? ""); // ""/all → leave the default
        if (["active", "handoff", "completed", "failed"].includes(f)) setFilter(f);
        if (byKey.board_group_by_workflow === true) setGroupBy("workflow");
      })
      .catch(() => {}); // defaults stand — these prefs are a nicety
  }, []);
  const stripVisible = !stripPrefs || stripPrefs.visible;
  const stripLimit = stripPrefs ? stripPrefs.limit : 4;

  /* shared move menu (nav-unification D5) — the same component + Undo toast
     the grid surface uses: active projects + mutuals (mutuals first, ⇌ tag),
     own project excluded; archived/delivered never offered (server-locked) */
  const canWrite = !!me && !me.viewing_as;
  const onMoveRequest = canWrite
    ? (j: Job, el: HTMLElement) => setMove({ job: j, anchor: el.getBoundingClientRect() })
    : undefined;
  const moveDests = (jobProj: string | null): MoveDest[] =>
    (projects || [])
      .filter((p) => !p.archived && !p.delivered && p.name !== jobProj)
      .map((p) => ({ name: p.name, kind: (p.kind === "mutual" ? "mutual" : "project") as "project" | "mutual" }))
      .sort((a, b) => (a.kind === b.kind ? a.name.localeCompare(b.name) : a.kind === "mutual" ? -1 : 1));

  const shown = useMemo(
    () =>
      jobs.filter(
        (j) =>
          (filter === "all" || j.status === filter) &&
          (!agentF || j.agent.id === agentF) &&
          (!typeF || (j.work_type || "custom") === typeF) &&
          (folderF === "all" || j.folder === folderF), // container filter — orthogonal to the rest
      ),
    [jobs, filter, agentF, typeF, folderF],
  );

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const j of jobs) c[j.status] = (c[j.status] || 0) + 1;
    return c;
  }, [jobs]);

  const typeCounts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const j of jobs) {
      const t = j.work_type || "custom";
      c[t] = (c[t] || 0) + 1;
    }
    return Object.entries(c).sort((a, b) => b[1] - a[1]);
  }, [jobs]);

  const grouped = useMemo(() => {
    if (groupBy !== "workflow") return null;
    const m = new Map<string, Job[]>();
    for (const j of shown) {
      const k = j.work_type || "custom";
      m.set(k, [...(m.get(k) || []), j]);
    }
    return [...m.entries()];
  }, [shown, groupBy]);

  // Hydration-safe: SSR + first client paint return null (AppShell shows the
  // shared placeholder); the login/app branch only happens after mount.
  const [clientAuth, setClientAuth] = useState(false);
  useEffect(() => setClientAuth(true), []);
  if (!clientAuth) return null;
  if (!token()) return <Login />;

  async function doSearch() {
    if (!q.trim()) return;
    try {
      setResults((await api.search(q.trim())).results);
      setAskRes(null);
    } catch (e: any) {
      if (e.auth) return setToken(null);
      setActErr(e.message);
    }
  }

  async function doAsk() {
    if (!askQ.trim() || askBusy) return;
    setAskBusy(true);
    setActErr("");
    try {
      setAskRes(await api.query(askQ.trim()));
      setResults(null);
    } catch (e: any) {
      setAskBusy(false);
      if (e.auth) return setToken(null);
      setActErr(e.message);
    }
    setAskBusy(false);
  }

  // Unified surface bar (nav-unification phase 1, mockup app-rail v3 `.chead`) —
  // the same bar on every surface. The surface switch is the single source of
  // truth: the highlight follows the shell's `view` pref (grid · board).
  const SURFACES: SurfaceOpt[] = [
    { value: "grid", label: "grid", icon: "grid" },
    { value: "board", label: "board", icon: "kanban" },
  ];
  const barRight = (
    <>
      {view === "board" && (
        <span className="flex items-center gap-2">
          <span className="text-[11px] text-zinc-600">group by</span>
          <Seg
            items={[
              { value: "none", label: "flat" },
              { value: "workflow", label: "workflow" },
            ]}
            value={groupBy}
            onChange={(v) => setGroupBy(v)}
          />
        </span>
      )}
    </>
  );
  const bar = (
    <SurfaceBar
      title="Board"
      surfaces={SURFACES}
      active={view}
      onSurface={(v) => setView(v as "grid" | "board")}
      right={barRight}
    />
  );

  // grid is a full-height app (mock parity: the surface fills the viewport and
  // its chrome — toolbars, legend — stays above the fold). The board keeps the
  // padded, scrollable page.
  return view === "grid" ? (
    <div className="flex w-full flex-col bg-zinc-950" style={{ height: "calc(100vh - var(--surfacebar-h, 0px))" }}>
      {bar}
      <div className="min-h-0 flex-1">
        <GridCardsShell />
      </div>
    </div>
  ) : (
    <div className="w-full">
      {bar}
      <main className="w-full px-4 pb-16">
      <>

        {/* stats strip */}
        <section className="mt-4 flex flex-wrap items-center gap-2">
          <Stat label="total" n={jobs.length} cls="text-zinc-200" />
          {FILTERS.filter((f) => f.id !== "all").map((f) => (
            <Stat
              key={f.id}
              label={f.label}
              n={counts[f.id] || 0}
              cls={STATUS[f.id]?.text || "text-zinc-300"}
            />
          ))}
          <span className="ml-auto text-xs text-zinc-600">
            {jobs.reduce((a, j) => a + (j.tokens_in || 0), 0).toLocaleString()} tokens in · $
            {jobs.reduce((a, j) => a + (j.cost_usd || 0), 0).toFixed(2)} total
          </span>
        </section>

        {/* Chat sessions — first-class cards (Proposal A), replacing the glance strip.
            Visibility + card count are user-level settings; the full log, filters,
            and hide stay in the Admin console (Connections). */}
        <ChatSessions sessions={sessions} visible={stripVisible} limit={stripLimit} />

        {/* controls */}
        <section className="mt-4 flex flex-wrap items-center gap-2">
          <div className="flex overflow-hidden rounded-lg border border-zinc-800">
            {FILTERS.map((f) => (
              <button
                key={f.id}
                onClick={() => {
                  setFilter(f.id);
                  setResults(null);
                }}
                className={`px-3 py-1.5 text-xs ${
                  filter === f.id ? "bg-zinc-100 font-medium text-zinc-950" : "text-zinc-400 hover:bg-zinc-900"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
          {/* container filter — the rail lives on wide screens; this select is its narrow-screen twin */}
          <select
            value={folderF}
            onChange={(e) => setFolderF(e.target.value)}
            title="filter by project folder"
            className="rounded-lg border border-zinc-800 bg-zinc-950 px-2 py-1.5 text-xs text-zinc-300 outline-none lg:hidden"
          >
            <option value="all">all folders</option>
            {folders.map((f) => (
              <option key={f.name} value={f.name}>
                {f.name} ({f.jobs})
              </option>
            ))}
          </select>
          {me && me.agents.length > 0 && (
            <select
              value={agentF}
              onChange={(e) => setAgentF(e.target.value)}
              className="rounded-lg border border-zinc-800 bg-zinc-950 px-2 py-1.5 text-xs text-zinc-300 outline-none"
            >
              <option value="">all agents</option>
              {me.agents.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name} ({a.provider})
                </option>
              ))}
            </select>
          )}
          {typeCounts.length > 1 && (
            <div className="flex flex-wrap items-center gap-1">
              <span className="text-[10px] uppercase tracking-wider text-zinc-600">workflow</span>
              {typeCounts.map(([t, n]) => (
                <button
                  key={t}
                  onClick={() => setTypeF(typeF === t ? "" : t)}
                  title={WORKFLOW_META[t]?.label || t}
                  className={`rounded-md border px-1.5 py-1 text-[11px] ${
                    typeF === t
                      ? "border-zinc-500 bg-zinc-100 font-medium text-zinc-950"
                      : "border-zinc-800 text-zinc-400 hover:bg-zinc-900"
                  }`}
                >
                  {WORKFLOW_META[t]?.icon || "•"} {t} <span className={typeF === t ? "text-zinc-500" : "text-zinc-600"}>{n}</span>
                </button>
              ))}
            </div>
          )}
          {/* board grouping moved to the surface bar (group by · flat | workflow) */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              doSearch();
            }}
            className="ml-auto flex"
          >
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="search the work log… e.g. 'jitter'"
              className="w-56 rounded-l-lg border border-zinc-800 bg-zinc-950 px-3 py-1.5 text-xs outline-none placeholder:text-zinc-600 focus:border-zinc-500"
            />
            <button className="rounded-r-lg border border-l-0 border-zinc-800 bg-zinc-900 px-3 text-xs text-zinc-300 hover:bg-zinc-800">
              search
            </button>
          </form>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              doAsk();
            }}
            className="flex"
          >
            <input
              value={askQ}
              onChange={(e) => setAskQ(e.target.value)}
              placeholder="ask… e.g. 'what did scout do about the retry jitter?'"
              className="w-72 rounded-l-lg border border-zinc-700 bg-zinc-950 px-3 py-1.5 text-xs outline-none placeholder:text-zinc-600 focus:border-zinc-400"
            />
            <button
              disabled={askBusy}
              className="rounded-r-lg border border-l-0 border-zinc-700 bg-zinc-100 px-3 text-xs font-medium text-zinc-950 hover:bg-white disabled:opacity-50"
            >
              {askBusy ? "thinking…" : "ask"}
            </button>
          </form>
        </section>

        {(err || actErr) && (
          <div className="mt-3 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">{err || actErr}</div>
        )}

        {/* search results */}
        {results && (
          <section className="mt-4 rounded-xl border border-zinc-800 bg-zinc-900/40">
            <div className="border-b border-zinc-800 px-3 py-2 text-xs text-zinc-500">
              {results.length} result{results.length === 1 ? "" : "s"} for “{q}”
            </div>
            {results.map((r, i) => (
              <Link
                key={i}
                href={`/job/${r.job_id}`}
                className="flex items-start gap-3 border-b border-zinc-800/60 px-3 py-2.5 text-sm last:border-0 hover:bg-zinc-900"
              >
                <span className="mt-0.5 text-xs text-zinc-600">
                  {r.user} / {r.agent}
                </span>
                <span className={`mt-0.5 shrink-0 text-xs ${STATUS[r.job_status]?.text || "text-zinc-500"}`}>{r.job_status}</span>
                {r.match && (
                  <span
                    title={r.match === "semantic" ? "semantic (embedding) match" : "full-text match"}
                    className={`mt-0.5 shrink-0 rounded border px-1 text-[10px] ${
                      r.match === "semantic"
                        ? "border-indigo-500/40 bg-indigo-500/10 text-indigo-300"
                        : "border-zinc-700 bg-zinc-800/60 text-zinc-400"
                    }`}
                  >
                    {r.match === "semantic" ? "◈ semantic" : "text"}
                    {typeof r.score === "number" ? ` ${r.score}` : ""}
                  </span>
                )}
                <span className="min-w-0 flex-1 truncate text-zinc-300">
                  <span className={EVENT_TEXT[r.event.type] || "text-zinc-400"}>[{r.event.type}]</span> {r.event.text}
                </span>
                <span className="shrink-0 text-xs text-zinc-600">{ago(r.event.at)}</span>
              </Link>
            ))}
            {results.length === 0 && <div className="px-3 py-4 text-sm text-zinc-500">nothing found</div>}
          </section>
        )}

        {/* ask answer */}
        {askRes && (
          <section className="mt-4 rounded-xl border border-indigo-500/30 bg-indigo-500/5">
            <div className="flex items-center justify-between border-b border-indigo-500/20 px-3 py-2">
              <span className="text-xs text-indigo-300/80">answer · {askQ}</span>
              <span className="rounded border border-zinc-700 bg-zinc-900 px-1.5 py-0.5 text-[10px] text-zinc-400">model: {askRes.model}</span>
            </div>
            <div className="whitespace-pre-wrap px-3 py-3 text-sm leading-6 text-zinc-200">{askRes.answer}</div>
            {askRes.sources.length > 0 && (
              <div className="border-t border-indigo-500/20 px-3 py-2">
                <div className="mb-1.5 text-[10px] uppercase tracking-wider text-zinc-500">sources</div>
                <div className="flex flex-col gap-1">
                  {askRes.sources.map((s, i) => (
                    <Link
                      key={i}
                      href={`/job/${s.job_id}`}
                      className="flex items-center gap-2 text-xs text-zinc-400 hover:text-zinc-200"
                    >
                      <span className="shrink-0 text-zinc-600">{s.user}/{s.agent} · seq {s.seq}</span>
                      <span className="min-w-0 flex-1 truncate">{s.text}</span>
                    </Link>
                  ))}
                </div>
              </div>
            )}
          </section>
        )}

        {/* board — flat, or grouped by workflow (P6); folder-filtered via the rail */}
        {grouped ? (
          <div className="mt-5 space-y-5">
            {grouped.map(([t, list]) => (
              <section key={t}>
                <div className="mb-2 flex items-center gap-2">
                  <WorkflowBadge type={t} />
                  <span className="text-xs text-zinc-600">
                    {list.length} job{list.length === 1 ? "" : "s"}
                  </span>
                </div>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4 2xl:grid-cols-5">
                  {list.map((j) => (
                    <JobCard key={j.id} j={j} onMoveRequest={onMoveRequest} />
                  ))}
                </div>
              </section>
            ))}
            {shown.length === 0 && !err && <BoardEmpty />}
          </div>
        ) : (
          <section className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4 2xl:grid-cols-5">
            {shown.map((j) => (
              <JobCard key={j.id} j={j} onMoveRequest={onMoveRequest} />
            ))}
            {shown.length === 0 && !err && <BoardEmpty />}
          </section>
        )}
          </>
      </main>

      {/* shared move menu (D5) — the board cards open it; one menu on every surface */}
      {move && (
        <MoveMenu
          job={{ id: move.job.id, task: move.job.task, project: move.job.project }}
          destinations={moveDests(move.job.project)}
          anchor={move.anchor}
          onMove={(id, p) => api.moveJob(id, p || "")}
          onCreate={(n, g) => api.createProject({ name: n, kind: "project", goal: g })}
          onRefresh={refresh}
          onClose={() => setMove(null)}
        />
      )}
    </div>
  );
}

function BoardEmpty() {
  return (
    <div className="col-span-full rounded-xl border border-dashed border-zinc-800 px-4 py-10 text-center text-sm text-zinc-500">
      No jobs here yet. Register an agent (Claude Desktop, OpenAI, or local) and have it call <code>job_create</code> —
      its work will show up live.
    </div>
  );
}

const EVENT_TEXT: Record<string, string> = {
  progress: "text-emerald-400",
  decision: "text-sky-400",
  error: "text-rose-400",
  tool_call: "text-violet-400",
  handoff: "text-sky-300",
  artifact: "text-amber-400",
  system: "text-zinc-500",
  note: "text-zinc-500",
};

function Stat({ label, n, cls }: { label: string; n: number; cls: string }) {
  return (
    <div className="flex items-baseline gap-1.5 rounded-lg border border-zinc-800/80 bg-zinc-900/40 px-3 py-1.5">
      <span className={`text-sm font-semibold ${cls}`}>{n}</span>
      <span className="text-[11px] text-zinc-500">{label}</span>
    </div>
  );
}
