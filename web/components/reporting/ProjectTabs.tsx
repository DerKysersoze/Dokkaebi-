"use client";

/**
 * ProjectTabs — the project context bar (dashboard mockup v3.6, layout A).
 *
 * THE fix for the invisible scope (review finding P0 #1): the current surface
 * sets the feed's project invisibly (localStorage / biggest project, no UI to
 * switch). This is a visible row of project tabs — one click to re-scope the
 * feed + work section — and each tab tells you at a glance whether that project
 * has fresh summaries, something in flight, or needs attention (mockup
 * `projectStatus`). Archived/delivered projects are tagged, never hidden.
 *
 * The tabs overflow-scroll horizontally when there are many projects (the
 * mockup's `.ptabs`); the selected tab is scrolled into view + pulsed when the
 * selection changes from elsewhere (the containers tree) — mockup v3.5
 * `revealActiveTab`.
 */
import { useEffect, useRef } from "react";
import type { ProjectListItem, ReportFeedEntry } from "../../lib/api";
import { ago } from "../ui";

/** Per-project at-a-glance state — the mockup's projectStatus(), same rules:
    live > needs-attention > ready > never-summarized. */
function statusFor(p: ProjectListItem, entries: ReportFeedEntry[]): { dot: string; text: string } {
  const live = entries.filter((e) => e.state === "requested" || e.state === "in_progress").length;
  const bad = entries.filter((e) => e.state === "stalled" || e.state === "failed").length;
  const fed = entries.filter((e) => e.state === "fed");
  if (live) return { dot: "bg-cyan-400 animate-pulse", text: "in progress…" };
  if (bad) return { dot: "bg-amber-400", text: `${bad} needs attention` };
  if (fed.length) {
    const latest = fed
      .map((e) => e.fed_at || e.created_at)
      .sort((a, b) => b.localeCompare(a))[0];
    return { dot: "bg-emerald-400", text: `${fed.length} summar${fed.length === 1 ? "y" : "ies"} · last ${ago(latest)}` };
  }
  return { dot: "bg-zinc-600", text: "never summarized" };
}

type Props = {
  projects: ProjectListItem[]; // ordered (active first)
  selected: string | null;
  feedsByProject: Record<string, ReportFeedEntry[]>;
  onSelect: (name: string) => void;
};

export function ProjectTabs({ projects, selected, feedsByProject, onSelect }: Props) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const activeRef = useRef<HTMLButtonElement>(null);

  // v3.5 — when the selection changes, scroll the active tab into view (centered)
  // so the top rail visibly agrees with the containers-tree / feed selection.
  useEffect(() => {
    const wrap = wrapRef.current;
    const act = activeRef.current;
    if (!wrap || !act) return;
    const wr = wrap.getBoundingClientRect();
    const tr = act.getBoundingClientRect();
    const left = wrap.scrollLeft + (tr.left - wr.left) - wrap.clientWidth / 2 + tr.width / 2;
    wrap.scrollTo({ left: Math.max(0, left), behavior: "smooth" });
  }, [selected]);

  if (!projects.length) return null;

  return (
    <div
      ref={wrapRef}
      className="flex gap-1.5 overflow-x-auto px-0.5 py-0.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
    >
      {projects.map((p) => {
        const active = p.name === selected;
        const st = statusFor(p, feedsByProject[p.name] || []);
        const archived = p.archived || p.delivered;
        return (
          <button
            key={p.name}
            ref={active ? activeRef : undefined}
            onClick={() => onSelect(p.name)}
            title={p.name}
            aria-pressed={active}
            className={`flex min-w-[132px] max-w-[212px] flex-none flex-col items-start gap-px rounded-[10px] border px-3 py-1.5 text-left transition-colors ${
              active
                ? "border-cyan-400/55 bg-gradient-to-b from-cyan-900/45 to-cyan-950/45"
                : "border-zinc-800 bg-zinc-950/70 hover:border-zinc-600"
            }`}
          >
            <span className="flex max-w-[188px] items-center gap-1.5 text-[12.5px] font-bold text-zinc-200">
              <span className={`h-1.5 w-1.5 flex-none rounded-full ${st.dot}`} />
              <span className="truncate">{p.name}</span>
              {archived && (
                <span className="flex-none rounded-md border border-zinc-700 bg-zinc-900 px-1.5 py-px text-[9px] font-bold uppercase tracking-wide text-zinc-500">
                  {p.delivered ? "delivered" : "archived"}
                </span>
              )}
            </span>
            <span className="max-w-[188px] truncate text-[10.5px] text-zinc-500">{st.text}</span>
          </button>
        );
      })}
    </div>
  );
}