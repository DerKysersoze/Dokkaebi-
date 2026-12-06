"use client";

/**
 * Left rail — containers of all work (docs/project-folders.md).
 * Vertical, scrollable folder tree: `all work` root · project folders with
 * counts (expand/collapse) · job rows with status dot + type icon + task +
 * `#id6` watermark · linked sessions as indented sub-rows under their job.
 * The rail is JOBS ONLY — MCP connections live in the Admin console
 * (docs/mockups/admin-area/README.md); Unsorted holds jobs only.
 * Move affordance: jobs sitting in Unsorted → pick an existing folder or type a new one.
 */

import { useMemo, useState } from "react";
import Link from "next/link";
import { api, Folder, Job, MCPSession } from "../lib/api";
import { STATUS } from "./ui";
import { TONE_COLOR, WORKFLOW_META } from "../lib/workflows";

const UNSORTED = "Unsorted";
const short = (id: string) => "#" + (id || "").slice(0, 6);

type Props = {
  folders: Folder[]; // ordered rail from GET /folders (Unsorted last)
  jobs: Job[]; // every job — folder already resolved server-side
  sessions: MCPSession[]; // with orphan / project / folder
  selected: string | null; // last item the user clicked — highlight follows it (null = nothing highlighted)
  onFolder: (name: string) => void;
  refresh: () => Promise<void> | void; // re-pull board + rail after a move lands
};

export function Sidebar({ folders, jobs, sessions, selected, onFolder, refresh }: Props) {
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [moveKey, setMoveKey] = useState<string | null>(null); // "j:{id}" — jobs only (sessions live in Admin)
  const [draftSel, setDraftSel] = useState(""); // "" | folder name | "__new"
  const [draftNew, setDraftNew] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  // Linked sessions group under their job (one query-free pass client-side).
  const linkedByJob = useMemo(() => {
    const m: Record<string, MCPSession[]> = {};
    for (const s of sessions) if (s.first_job_id) (m[s.first_job_id] ||= []).push(s);
    return m;
  }, [sessions]);

  const totals = useMemo(
    () => ({ jobs: folders.reduce((a, f) => a + f.jobs, 0) }), // rail is jobs-only
    [folders],
  );

  function openMove(key: string) {
    setErr("");
    setDraftSel("");
    setDraftNew("");
    setMoveKey(key);
  }

  async function submitMove() {
    if (!moveKey) return;
    const name = draftSel === "__new" ? draftNew.trim() : (draftSel || "").trim();
    if (!name) {
      setErr("pick a folder — or type a new one");
      return;
    }
    setBusy(true);
    setErr("");
    try {
      const [, id] = moveKey.split(":");
      await api.moveJob(id, name);
      setMoveKey(null);
      await refresh(); // the item lands in its new folder — re-pull board + rail
    } catch (e: any) {
      if (e.auth) throw e; // dead token → let the page bounce to login
      setErr(e.message || String(e));
    } finally {
      setBusy(false);
    }
  }

  function moveForm(key: string) {
    if (moveKey !== key) return null;
    const target = draftSel === "__new" ? draftNew.trim() : (draftSel || "").trim();
    return (
      <div className="mx-1 mb-1.5 ml-[26px] rounded-lg border border-zinc-800 bg-zinc-950/80 p-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <select
            value={draftSel}
            onChange={(e) => setDraftSel(e.target.value)}
            className="min-w-0 rounded-md border border-zinc-700 bg-zinc-950 px-2 py-1 text-[11px] text-zinc-300 outline-none"
          >
            <option value="">move to…</option>
            {folders
              .filter((f) => f.name !== UNSORTED)
              .map((f) => (
                <option key={f.name} value={f.name}>
                  {f.name}
                </option>
              ))}
            <option value="__new">+ new folder…</option>
          </select>
          {(draftSel === "__new" || draftNew) && (
            /* free-text name for a brand-new folder */
            <input
              autoFocus
              value={draftNew}
              onChange={(e) => setDraftNew(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && submitMove()}
              placeholder="new folder name…"
              className="w-32 rounded-md border border-zinc-700 bg-zinc-950 px-2 py-1 text-[11px] outline-none placeholder:text-zinc-600 focus:border-zinc-400"
            />
          )}
          <button
            onClick={submitMove}
            disabled={busy || !target}
            className="rounded-md bg-zinc-100 px-2.5 py-1 text-[11px] font-medium text-zinc-950 hover:bg-white disabled:opacity-40"
          >
            {busy ? "moving…" : "move"}
          </button>
          <button onClick={() => setMoveKey(null)} className="rounded-md px-1.5 py-1 text-[11px] text-zinc-500 hover:text-zinc-200">
            ×
          </button>
        </div>
        {err && <div className="mt-1.5 text-[11px] leading-4 text-rose-400">{err}</div>}
      </div>
    );
  }

  return (
    <aside className="hidden w-[264px] shrink-0 lg:block">
      {/* nav-unification phase 2: parks below the shell-owned SurfaceBar slot
          row — --surfacebar-h is 0px wherever no bar renders. */}
      <div
        className="sticky flex flex-col gap-1 overflow-y-auto border-r border-zinc-800/70 bg-zinc-950/60 px-3 py-4 [scrollbar-width:thin]"
        style={{ top: "var(--surfacebar-h, 0px)", height: "calc(100vh - var(--surfacebar-h, 0px))" }}
      >
        <div className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-600">
          containers · all work
        </div>

        {/* root — clears the folder filter */}
        <button
          onClick={() => onFolder("all")}
          title="show every container"
          className={`flex items-center justify-between rounded-md px-2 py-1.5 text-left ${
            selected === "all" ? "bg-zinc-800/80" : "hover:bg-zinc-900/70"
          }`}
        >
          <span className="flex min-w-0 items-center gap-2">
            <span className="text-[13px] text-zinc-500">◈</span>
            <span className={`truncate text-[13px] font-medium ${selected === "all" ? "text-zinc-100" : "text-zinc-300"}`}>
              all work
            </span>
          </span>
          <span className="shrink-0 pl-2 text-[10px] tabular-nums text-zinc-600">
            {totals.jobs} job{totals.jobs === 1 ? "" : "s"}
          </span>
        </button>

        {/* project folders — server order: alphabetical, Unsorted sinks to bottom */}
        {folders.map((f) => {
          const isCollapsed = !!collapsed[f.name];
          const fJobs = jobs.filter((j) => j.folder === f.name); // loaded updated_at desc
          return (
            <section key={f.name}>
              <div className="flex items-center rounded-md pr-1 pl-0.5 hover:bg-zinc-900/70">
                <button
                  onClick={() => onFolder(f.name)}
                  title={`filter the board to “${f.name}”`}
                  className={`flex min-w-0 flex-1 items-center gap-2 px-2 py-1.5 text-left ${
                    selected === f.name ? "bg-zinc-800/80" : ""
                  }`}
                >
                  <span className="truncate text-[13px] font-medium text-zinc-200">{f.name}</span>
                  {f.active_jobs > 0 && (
                    <span title={`${f.active_jobs} active job(s)`} className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
                  )}
                </button>
                <span className="shrink-0 pr-1 text-[10px] tabular-nums text-zinc-600">
                  {f.jobs}
                </span>
                <button
                  onClick={() => setCollapsed((c) => ({ ...c, [f.name]: !isCollapsed }))}
                  title={isCollapsed ? "expand" : "collapse"}
                  className="w-5 shrink-0 px-1 text-[9px] text-zinc-600 hover:text-zinc-300"
                >
                  {isCollapsed ? "▸" : "▾"}
                </button>
              </div>

              {!isCollapsed && (
                <div className="mt-0.5 space-y-px pb-1">
                  {/* jobs of this container */}
                  {fJobs.map((j) => {
                    const st = STATUS[j.status] || STATUS.paused;
                    const meta = WORKFLOW_META[j.work_type || "custom"] || WORKFLOW_META.custom;
                    return (
                      <div key={j.id}>
                        <div className="group flex items-center gap-1.5 pr-1 pl-[22px] py-0.5 hover:bg-zinc-900/70">
                          <span
                            title={`job ${j.status}`}
                            className={`h-1.5 w-1.5 shrink-0 rounded-full ${st.dot} ${j.status === "active" ? "animate-pulse" : ""}`}
                          />
                          <Link
                            href={`/job/${j.id}`}
                            title={`${j.task}\n${j.id}`}
                            className="flex min-w-0 flex-1 items-center gap-1.5 py-[3px]"
                          >
                            <span style={{ color: TONE_COLOR[meta.tone] || "#a1a1aa" }} className="shrink-0 text-[10px]">
                              {meta.icon}
                            </span>
                            <span className="truncate text-xs text-zinc-300 group-hover:text-zinc-200">{j.task}</span>
                          </Link>
                          <span title={j.id} className="shrink-0 font-mono text-[10px] text-zinc-600">
                            {short(j.id)}
                          </span>
                          {f.name === UNSORTED && (
                            <button
                              onClick={() => openMove("j:" + j.id)}
                              title="this job is unsorted — move it to a project folder"
                              className="shrink-0 rounded px-1 text-[11px] text-zinc-500 opacity-0 transition-opacity group-hover:opacity-100 hover:text-zinc-200 focus:opacity-100"
                            >
                              →
                            </button>
                          )}
                        </div>
                        {moveForm("j:" + j.id)}

                        {/* linked MCP sessions — attached to their job only (decision 3) */}
                        {(linkedByJob[j.id] || []).map((s) => (
                          <div
                            key={s.id}
                            title={`${(s.client_name || "MCP session") + " · " + s.tool_calls + " tool call(s)"}\n${s.id}`}
                            className="flex items-center gap-1.5 pr-2 pl-[34px] py-0 text-[11px] text-zinc-600"
                          >
                            <span className={`h-1 w-1 shrink-0 rounded-full ${!s.ended_at ? "bg-emerald-500/70" : "bg-zinc-700"}`} />
                            <span className="truncate">via {s.client_name || "MCP"} · {s.tool_calls} calls</span>
                            <span title={s.id} className="shrink-0 font-mono text-[10px]">
                              {short(s.id)}
                            </span>
                          </div>
                        ))}
                      </div>
                    );
                  })}

                  {fJobs.length === 0 && (
                    <div className="pl-[26px] py-1 text-[11px] italic text-zinc-700">empty</div>
                  )}
                </div>
              )}
            </section>
          );
        })}

        {folders.length === 0 && (
          <p className="mt-2 px-2 text-[11px] leading-5 text-zinc-600">
            No work yet. Jobs land here — under their project, or in Unsorted until you sort them.
          </p>
        )}
      </div>
    </aside>
  );
}
