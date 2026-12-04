"use client";

/**
 * MutualCard — the mutual-swarm detail (approved grid-surface rule, 2026-12-03):
 * a mutual's view shows its JOBS + "Shared to" — the projects using a job from
 * this swarm — each with a link to that project's card on the grid. There is no
 * "Sessions" section here (that panel is the app's admin connection log, not a
 * property of a swarm).
 *
 * Data: GET /api/v1/projects/{name} (core/projects.py project_view) — the same
 * source the grid project-detail card uses for shared links:
 *   - the swarm's assets  = the jobs whose `home` is this swarm
 *   - "Shared to"        = the union of those jobs' `shared_with` project names
 */

import { useEffect, useMemo, useState } from "react";
import { api, type CircleJob } from "../../lib/api";
import { ago, STATUS } from "../ui";
import { WORKFLOW_META, TONE_COLOR } from "../../lib/workflows";
import { Icon } from "../chrome/icons";

export function MutualCard({
  name,
  onClose,
  onOpenJob,
  onShowCard,
}: {
  name: string;
  onClose: () => void;
  onOpenJob: (id: string) => void;
  onShowCard: (projectName: string) => void;
}) {
  const [d, setD] = useState<any | null>(null);
  const [seedJobs, setSeedJobs] = useState<CircleJob[] | null>(null); // ?scale=1 preview swarm — no server record
  const [err, setErr] = useState("");

  useEffect(() => {
    let live = true;
    setD(null);
    setSeedJobs(null);
    setErr("");
    api
      .projectDetail(name)
      .then((x) => live && setD(x))
      .catch((e) => {
        if (!live) return;
        // The ?scale=1 preview swarms have no server record — fall back to the grid
        // seed so the scale test exercises the real card (jobs come from the seed).
        const fb = (window as any).GridBridge?.mutualSeed?.(name) || null;
        if (fb?.length) setSeedJobs(fb as CircleJob[]);
        else setErr(e.message || String(e));
      });
    return () => {
      live = false;
    };
  }, [name]);

  const jobs = useMemo(
    () =>
      ((d?.jobs as CircleJob[]) || seedJobs || [])
        .slice()
        .sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || ""))),
    [d, seedJobs],
  );

  // "Shared to": projects using an asset (job) that lives in this swarm.
  const sharedTo = useMemo(() => {
    const m = new Map<string, number>();
    for (const cj of (d?.jobs as CircleJob[]) || []) {
      if ((cj.home || null) !== name) continue;
      for (const p of cj.shared_with || []) if (p && p !== name) m.set(p, (m.get(p) || 0) + 1);
    }
    return [...m.entries()]
      .map(([p, n]) => ({ name: p, jobs: n }))
      .sort((a, b) => b.jobs - a.jobs || a.name.localeCompare(b.name));
  }, [d, name]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-[2px]" onClick={onClose}>
      <div
        className="max-h-[85vh] w-full max-w-[680px] overflow-y-auto rounded-xl border border-violet-500/40 bg-zinc-950 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* ── header ── */}
        <div className="sticky top-0 z-10 flex items-center gap-3 border-b border-zinc-800 bg-zinc-950/95 px-4 py-3 backdrop-blur">
          <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-violet-500/40 bg-violet-500/10 text-violet-300">
            <Icon name="layers" size={16} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <h2 className="truncate text-[14px] font-semibold text-zinc-100">{name}</h2>
              <span className="shrink-0 rounded border border-violet-500/40 bg-violet-500/10 px-1.5 py-px text-[9.5px] font-medium uppercase tracking-wider text-violet-300">
                mutual · shared bucket
              </span>
            </div>
            <div className="text-[10.5px] text-zinc-500">
              goal-free by design — a shared job bucket; jobs here can be shared into projects
            </div>
          </div>
          <button
            className="shrink-0 rounded-md border border-zinc-700 px-2.5 py-1 text-[11px] text-zinc-400 hover:border-zinc-500 hover:text-zinc-200"
            onClick={onClose}
          >
            close
          </button>
        </div>

        <div className="space-y-4 p-4">
          {err && (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-[12px] text-rose-300">
              {err}
            </div>
          )}

          {/* ── the swarm's jobs ── */}
          <section>
            <h3 className="text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500">
              work in this swarm
            </h3>
            <span className="ml-2 text-[10px] text-zinc-600">{jobs.length} jobs</span>
            {seedJobs && (
              <div className="mt-1.5 rounded-md border border-dashed border-zinc-800 px-3 py-2 text-[10.5px] leading-relaxed text-zinc-600">
                preview data — this swarm is part of the grid&rsquo;s scale preview (?scale=1) and has no server record,
                so its jobs come from the grid seed.
              </div>
            )}
            <div className="mt-2 space-y-1">
              {jobs.map((j) => {
                const st = STATUS[j.status] || STATUS.paused;
                const m = WORKFLOW_META[j.work_type || "custom"] || WORKFLOW_META.custom;
                return (
                  <button
                    key={j.job_id}
                    onClick={() => onOpenJob(j.job_id)}
                    title={`${j.task} — click for details`}
                    className="flex w-full items-center gap-2.5 rounded-lg border border-zinc-800/80 bg-zinc-900/40 px-3 py-2 text-left hover:border-zinc-600 hover:bg-zinc-900"
                  >
                    <span className="w-4 shrink-0 text-center text-[12px]" style={{ color: TONE_COLOR[m.tone] || "#a1a1aa" }}>
                      {m.icon}
                    </span>
                    <span className="min-w-0 flex-1 truncate text-[12.5px] text-zinc-200">{j.task}</span>
                    {(j.shared_with || []).length > 0 && (
                      <span
                        className="shrink-0 rounded border border-violet-500/40 bg-violet-500/10 px-1.5 py-px text-[9.5px] font-medium text-violet-300"
                        title={`shared to ${(j.shared_with || []).join(", ")}`}
                      >
                        shared · {(j.shared_with || []).length}
                      </span>
                    )}
                    <span className={`flex shrink-0 items-center gap-1 text-[10.5px] ${st.text}`}>
                      <span className={`h-1.5 w-1.5 rounded-full ${st.dot} ${j.status === "active" ? "animate-pulse" : ""}`} />
                      {j.status}
                    </span>
                    <span className="shrink-0 text-[10.5px] text-zinc-600">{ago(j.updated_at)}</span>
                  </button>
                );
              })}
              {!err && jobs.length === 0 && (
                <div className="rounded-lg border border-dashed border-zinc-800 px-3.5 py-3 text-[11.5px] text-zinc-600">
                  no work here yet — move cards into this swarm from the grid
                </div>
              )}
            </div>
          </section>

          {/* ── Shared to — replaces "Sessions" for mutuals (approved rule) ── */}
          <section className="rounded-lg border border-zinc-800/80">
            <div className="flex items-center gap-2 px-3.5 pt-3">
              <h3 className="text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500">shared to</h3>
              <span className="text-[10px] text-zinc-600">
                projects using a job from this swarm — the link lands on that project's card on the grid
              </span>
            </div>
            <div className="px-3.5 pb-3.5 pt-2.5">
              {err ? null : sharedTo.length === 0 ? (
                <div className="rounded-lg border border-dashed border-zinc-800 px-3.5 py-3 text-[11.5px] text-zinc-600">
                  no project has shared in a job from this swarm yet — link one from the graph surface and it
                  will show up here.
                </div>
              ) : (
                <div className="space-y-1">
                  {sharedTo.map((r) => (
                    <div
                      key={r.name}
                      className="flex items-center gap-2.5 rounded-lg border border-zinc-800/80 bg-zinc-900/40 px-3 py-2"
                    >
                      <span className="grid h-6 w-6 shrink-0 place-items-center rounded-md border border-zinc-700 bg-zinc-900 text-zinc-400">
                        <Icon name="folder" size={13} />
                      </span>
                      <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-zinc-200">{r.name}</span>
                      <span className="shrink-0 text-[10.5px] text-zinc-600">
                        {r.jobs} job{r.jobs === 1 ? "" : "s"} shared
                      </span>
                      <button
                        className="flex shrink-0 items-center gap-1.5 rounded-md border border-zinc-700 px-2 py-0.5 text-[10.5px] font-medium text-zinc-300 hover:border-sky-500/50 hover:text-sky-300"
                        onClick={() => onShowCard(r.name)}
                        title="jump to this project's card on the grid"
                      >
                        <Icon name="external" size={12} /> card
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
