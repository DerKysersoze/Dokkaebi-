"use client";

/**
 * WorkSection — the collapsible "Work on this project" section (dashboard
 * mockup v3.2/v3.6, layout A). The in-depth run detail, in place: collapsed
 * it's a single header row; opening it shows the selected project's work jobs
 * as cards, and clicking a card expands it in place to the full run — work-type
 * badge, status, progress, facts, the event timeline (type-colored), tokens ·
 * cost · model · agent, and "open full job page ↗".
 *
 * This replaces the old left-column "every project × 8 slim cards" wall (review
 * finding P0 #2 — board duplicates dominating the Reports surface). It is scoped
 * to the selected project only and defaults collapsed — the user opens it when
 * they want the detail (the mockup's S.workOpen:false default).
 *
 * The event timeline is lazy-fetched (api.job → JobDetail.events) the first time
 * a card is expanded, then cached — the shell's job list carries facts/status but
 * not the full event log.
 */
import { useState } from "react";
import Link from "next/link";
import type { Job, JobDetail, ProjectListItem } from "../../lib/api";
import { api } from "../../lib/api";
import { STATUS, EVENT_META, ago } from "../ui";
import { TONE_BADGE, WORKFLOW_META } from "../../lib/workflows";
import { Icon } from "../chrome/icons";

const MAX_CARDS = 8;

export function WorkSection({ project, jobs }: { project: ProjectListItem | null; jobs: Job[] }) {
  const [open, setOpen] = useState(false);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [details, setDetails] = useState<Record<string, JobDetail | null>>({});

  // Reset the section when the scoped project changes (the documented
  // "adjust state on prop change" pattern — no effect flash).
  const [prevName, setPrevName] = useState(project?.name);
  if (project?.name !== prevName) {
    setPrevName(project?.name);
    setExpanded({});
    setOpen(false);
  }

  function toggleJob(id: string) {
    const willExpand = !expanded[id];
    setExpanded((prev) => {
      const next = { ...prev };
      if (next[id]) delete next[id];
      else next[id] = true;
      return next;
    });
    // lazy-fetch the run's event timeline on first expand, then cache it
    if (willExpand && details[id] === undefined) {
      api
        .job(id)
        .then((d) => setDetails((p) => ({ ...p, [id]: d })))
        .catch(() => setDetails((p) => ({ ...p, [id]: null })));
    }
  }

  const shown = jobs.slice(0, MAX_CARDS);
  const more = jobs.length - shown.length;

  return (
    <section className="mb-5">
      {/* header — the collapse/open control (the little arrow, mockup v3.3) */}
      <button
        onClick={() => setOpen((o) => !o)}
        className="group flex items-center gap-2 py-0.5 select-none"
        title={open ? "hide the project's work jobs" : "show the project's work jobs"}
      >
        <span className="text-[11px] text-zinc-500 group-hover:text-zinc-300">{open ? "▾" : "▸"}</span>
        <span className="text-[11px] font-extrabold uppercase tracking-[0.1em] text-zinc-400 group-hover:text-zinc-300">
          Work on this project
        </span>
        <span className="rounded-full border border-zinc-800 bg-zinc-950/70 px-2 text-[11px] text-zinc-500">
          {jobs.length ? `${shown.length} shown${more > 0 ? ` · ${more} more` : ""}` : "no jobs"}
        </span>
        {open && <span className="text-[11px] text-zinc-600">click a card to expand the run</span>}
      </button>

      {open && (
        shown.length ? (
          <div className="mt-2.5 grid grid-cols-1 gap-2.5 xl:grid-cols-2">
            {shown.map((j) => {
              const st = STATUS[j.status] || STATUS.paused;
              const meta = WORKFLOW_META[j.work_type || "custom"] || WORKFLOW_META.custom;
              const exp = !!expanded[j.id];
              const det = details[j.id];
              return (
                <article
                  key={j.id}
                  onClick={() => toggleJob(j.id)}
                  className={`cursor-pointer rounded-xl border p-3 transition-all ${
                    exp
                      ? "border-cyan-400/40 bg-gradient-to-b from-cyan-950/40 to-zinc-900/50 xl:col-span-2"
                      : "border-zinc-800 bg-zinc-900/55 hover:-translate-y-px hover:border-zinc-600"
                  }`}
                >
                  {/* head — work badge · job id · status */}
                  <div className="mb-1.5 flex flex-wrap items-center gap-2">
                    <span className={`shrink-0 rounded-md border px-1.5 py-px text-[10px] font-bold ${TONE_BADGE[meta.tone] || TONE_BADGE.zinc}`}>
                      {meta.icon} {meta.label}
                    </span>
                    <span className="font-mono text-[10.5px] text-zinc-600">job·{j.id.slice(0, 8)}</span>
                    <span className={`ml-auto inline-flex items-center gap-1.5 text-[11px] font-semibold ${st.text}`}>
                      <span className={`h-1.5 w-1.5 rounded-full ${st.dot} ${j.status === "active" ? "animate-pulse" : ""}`} />
                      {j.status}
                    </span>
                  </div>

                  {/* task + progress */}
                  <div className="mb-2 text-[12.5px] font-medium leading-snug text-zinc-100">{j.task}</div>
                  {j.progress != null && (
                    <div className={`mb-2 h-1 overflow-hidden rounded-full bg-zinc-800 ${j.status === "paused" ? "" : ""}`}>
                      <div className={`h-full rounded-full ${j.status === "paused" ? "bg-amber-400" : "bg-emerald-400"}`} style={{ width: `${Math.max(0, Math.min(100, j.progress))}%` }} />
                    </div>
                  )}

                  {/* foot — updated · agent · cost · expand control */}
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-zinc-600">
                    <span>{ago(j.updated_at)}</span>·<span>{j.agent?.name || "—"}</span>
                    {j.cost_usd ? <>·<span>${j.cost_usd.toFixed(2)}</span></> : null}
                    <span className="ml-auto font-semibold text-zinc-500 group-hover:text-zinc-300">
                      {exp ? "▴ collapse" : "▾ expand run"}
                    </span>
                  </div>

                  {/* expanded run detail */}
                  {exp && (
                    <div className="mt-2.5 border-t border-dashed border-zinc-800 pt-2.5" onClick={(e) => e.stopPropagation()}>
                      {j.facts && j.facts.length > 0 && (
                        <>
                          <div className="mb-1.5 mt-1 text-[10px] font-extrabold uppercase tracking-[0.1em] text-zinc-500">Facts</div>
                          <div className="mb-2.5 flex flex-col gap-1">
                            {j.facts.map((f) => (
                              <div key={f.key} className="flex gap-2 text-[11.5px]">
                                <span className="w-[92px] flex-none font-mono text-[10.5px] text-zinc-600">{f.key}</span>
                                <span className="min-w-0 break-words text-zinc-300">{f.value}</span>
                              </div>
                            ))}
                          </div>
                        </>
                      )}

                      <div className="mb-1.5 text-[10px] font-extrabold uppercase tracking-[0.1em] text-zinc-500">
                        Run — {det ? `${det.events.length} event${det.events.length === 1 ? "" : "s"}` : "loading…"}
                      </div>
                      {det === null ? (
                        <div className="text-[11.5px] italic text-zinc-600">event timeline unavailable</div>
                      ) : det ? (
                        <div className="ml-0.5 flex flex-col gap-1 border-l-2 border-zinc-800 pl-3">
                          {det.events.slice(-40).map((ev) => {
                            const em = EVENT_META[ev.type] || { icon: "·", cls: "text-zinc-500" };
                            return (
                              <div key={ev.seq} className="flex items-baseline gap-2 text-[11.5px]">
                                <span className={`w-[86px] flex-none font-mono text-[10px] font-bold ${em.cls}`}>{em.icon} {ev.type}</span>
                                <span className="min-w-0 text-zinc-300">{ev.text}</span>
                                <span className="ml-auto flex-none font-mono text-[10px] text-zinc-600">{ago(ev.at)}</span>
                              </div>
                            );
                          })}
                        </div>
                      ) : (
                        <div className="text-[11.5px] text-zinc-600">loading the run timeline…</div>
                      )}

                      <div className="mt-2.5 flex flex-wrap items-center gap-x-3.5 gap-y-1 text-[11px] text-zinc-600">
                        <span>tokens <b className="font-semibold text-zinc-400">{(j.tokens_in || 0).toLocaleString()}→{(j.tokens_out || 0).toLocaleString()}</b></span>
                        {j.cost_usd ? <span>cost <b className="font-semibold text-zinc-400">${j.cost_usd.toFixed(2)}</b></span> : null}
                        {j.agent?.model ? <span>model <b className="font-semibold text-zinc-400">{j.agent.model}</b></span> : null}
                        <span>agent <b className="font-semibold text-zinc-400">{j.agent?.name || "—"}</b></span>
                        <Link href={`/job/${j.id}`} className="ml-auto inline-flex items-center gap-1 text-[11.5px] font-semibold text-cyan-300 hover:underline" onClick={(e) => e.stopPropagation()}>
                          open full job page <Icon name="chevron" size={11} className="rotate-[-45deg]" />
                        </Link>
                      </div>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        ) : (
          <div className="mt-2.5 rounded-xl border border-dashed border-zinc-800 p-4 text-center text-[11.5px] text-zinc-600">
            no work jobs on this project yet — a summary needs at least one job in the range.
          </div>
        )
      )}

      {open && more > 0 && (
        <div className="mt-2.5 text-center text-[11.5px] text-zinc-600">
          +{more} more — <Link href="/" className="text-cyan-300 hover:underline">see the board →</Link>
        </div>
      )}
    </section>
  );
}