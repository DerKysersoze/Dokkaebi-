import Link from "next/link";
import type { Job } from "../../lib/api";
import { Bar, CodeBadge, STATUS, ago } from "../ui";
import { Icon } from "../chrome/icons";
import { WORKFLOW_META } from "../../lib/workflows";

/** Variant C · editorial — the produced result is the headline.
 * Ported from docs/mockups/job-card/variant-c-editorial.html: type tab,
 * headline task, tone-tinted outcome panel (per-workflow accent), key/value
 * fact rows, slim labeled shape strip, bar + label. The card's foundation for
 * all future work (docs/project-folders.md). */

/** tone → [panel bg, border, text] — inline hex so the Tailwind scanner never has to see them */
const PANEL: Record<string, [string, string, string]> = {
  em: ["rgba(16,185,129,.09)", "rgba(16,185,129,.55)", "#34d399"],
  rose: ["rgba(244,63,94,.08)", "rgba(244,63,94,.55)", "#fb7185"],
  sky: ["rgba(56,189,248,.08)", "rgba(56,189,248,.55)", "#38bdf8"],
  amber: ["rgba(251,191,36,.07)", "rgba(251,191,36,.55)", "#fbbf24"],
  violet: ["rgba(167,139,250,.08)", "rgba(167,139,250,.55)", "#a78bfa"],
  zinc: ["rgba(63,63,70,.30)", "rgba(82,82,91,.6)", "#a1a1aa"],
};

const KIND_LABEL: Record<string, string> = {
  intake: "intake", work: "work", note: "note", blocker: "blocker", decision: "decide",
  handoff: "handoff", artifacts: "artifacts", system: "system", result: "result",
};

const STRIP_TONE: Record<string, string> = {
  intake: "zinc", work: "em", note: "zinc", blocker: "rose",
  decision: "sky", handoff: "sky", artifacts: "amber", system: "zinc",
};

/**
 * onMoveRequest — the shared move menu (nav-unification D5): pass a callback
 * to show the small move button; it gets (job, anchorEl). Omit for surfaces
 * that have no move affordance. The card body stays a pure "open the job" link.
 */
export function JobCard({ j, onMoveRequest }: { j: Job; onMoveRequest?: (j: Job, anchorEl: HTMLElement) => void }) {
  const st = STATUS[j.status] || STATUS.paused;
  const meta = WORKFLOW_META[j.work_type || "custom"] || WORKFLOW_META.custom;
  const [pBg, pBorder, pText] = PANEL[meta.tone] || PANEL.zinc;
  const blockers = (j.fingerprint || [])
    .filter((e) => e.kind === "blocker")
    .reduce((a, e) => a + (e.n || 0), 0);
  const stale = j.status === "active" && Date.now() - new Date(j.updated_at).getTime() > 30 * 60 * 1000;
  const line = j.outcome || j.headline;

  return (
    <Link
      href={`/job/${j.id}`}
      className={`group flex flex-col gap-2.5 rounded-xl border bg-zinc-900/50 p-4 transition-colors hover:bg-zinc-900 ${st.ring}`}
    >
      {/* head — kind of work as a tab · status · age */}
      <div className="flex items-center justify-between gap-2">
        <span
          title={`kind of work: ${meta.label}`}
          style={{ background: pBg, border: `1px solid ${pBorder}`, color: pText }}
          className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-[7px] px-2.5 py-[3px] text-[11px] font-bold tracking-wide"
        >
          <span>{meta.icon}</span> {meta.label}
        </span>
        <span className="flex shrink-0 items-center gap-1 whitespace-nowrap text-[11px]">
          <span className={st.text}>{j.status}</span>
          <span className="text-zinc-600">·</span>
          <span className="text-zinc-500">{ago(j.updated_at)}</span>
          {onMoveRequest && (
            <button
              type="button"
              title="Move this job — to a project, a mutual swarm, or back to unsorted"
              aria-label="Move this job"
              onClick={(e) => {
                e.preventDefault(); // don't follow the card link
                e.stopPropagation();
                onMoveRequest(j, e.currentTarget);
              }}
              className="-mr-1 -mt-0.5 rounded-md p-1 text-zinc-500 transition-colors hover:bg-zinc-800 hover:text-zinc-200 focus:outline-none focus:ring-1 focus:ring-zinc-500"
            >
              <Icon name="move" size={14} />
            </button>
          )}
        </span>
      </div>

      {/* headline task */}
      <h3 title={j.task} className="-mt-1 line-clamp-2 text-[15px] font-semibold leading-snug text-zinc-100">
        {j.task}
      </h3>

      {/* outcome — the result in the workflow's own terms, tone-tinted (zinc for a bare digest headline) */}
      {line &&
        (j.outcome ? (
          <div
            style={{ background: pBg, borderLeft: `3px solid ${pBorder}` }}
            className="flex items-baseline gap-2.5 rounded-lg px-3 py-[9px] text-[13px] leading-relaxed text-zinc-300"
          >
            <span style={{ color: pText }} className="shrink-0 text-sm">
              {meta.icon}
            </span>
            <span>{line}</span>
          </div>
        ) : (
          <div
            style={{ background: "rgba(63,63,70,.25)", borderLeft: "3px solid rgba(82,82,91,.6)" }}
            className="flex items-baseline gap-2.5 rounded-lg px-3 py-[9px] text-[13px] leading-relaxed text-zinc-400"
          >
            <span style={{ color: "#a1a1aa" }} className="shrink-0 text-sm">
              ◈
            </span>
            <span>{line}</span>
          </div>
        ))}

      {/* canonical facts — key/value rows; long values stay legible */}
      {(j.facts || []).length > 0 && (
        <div className="flex flex-col gap-[3.5px]">
          {j.facts.map((f) => (
            <div
              key={f.key}
              title={`${f.key}: ${f.value}`}
              className="grid grid-cols-[minmax(70px,120px)_1fr] items-baseline gap-2 text-xs"
            >
              <b className="truncate text-right font-mono text-[10.5px] font-medium text-zinc-500">{f.key}</b>
              <span className="min-w-0 text-zinc-300" style={{ overflowWrap: "anywhere" }}>
                {f.value}
              </span>
            </div>
          ))}
        </div>
      )}

      {/* shape of the workflow + count-based progress — pinned to the card's base */}
      <div className="mt-auto space-y-2 pt-1">
        {(j.fingerprint || []).length > 0 && (
          <div title="the shape of this job's workflow" className="flex gap-[3px] overflow-x-auto pb-0.5 [scrollbar-width:thin]">
            {j.fingerprint.map((e, i) => {
              const tone = e.kind === "result" ? (j.status === "failed" ? "rose" : "em") : STRIP_TONE[e.kind] || "zinc";
              const [bg, , text] = PANEL[tone] || PANEL.zinc;
              return (
                <span
                  key={i}
                  title={`${KIND_LABEL[e.kind] || e.kind} — ${e.n} event(s)`}
                  style={{ background: bg }}
                  className="flex h-[19px] shrink-0 items-center gap-1 whitespace-nowrap rounded-[5px] px-[7px] font-mono text-[9.5px] leading-none text-zinc-400"
                >
                  <i style={{ background: text }} className="h-1.5 w-1.5 shrink-0 rounded-full" />
                  {KIND_LABEL[e.kind] || e.kind} {e.n}
                </span>
              );
            })}
          </div>
        )}
        <Bar value={j.progress} active={j.status === "active" || j.status === "handoff"} label={j.progress_label} />
      </div>

      {/* meta — who · risk flags · cost */}
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-zinc-500">
        <span className="text-zinc-300">{j.agent.name}</span>
        <span className="text-zinc-700">·</span>
        <span>
          {j.agent.provider}
          {j.agent.model ? ` ${j.agent.model}` : ""}
        </span>
        {j.source === "imported" && (
          <span
            title="Imported from an MD work-log file — no MCP connection needed"
            className="text-violet-300/90"
          >
            <Icon name="download" size={11} className="inline -mt-px" /> imported
          </span>
        )}
        {stale && (
          <span title="still active but no activity for 30+ minutes" className="text-amber-400">
            stale
          </span>
        )}
        {blockers > 0 && (
          <span title={`${blockers} blocker event(s) in the work log`} className="text-rose-400">
            <Icon name="flag" size={11} className="inline -mt-px" /> {blockers}
          </span>
        )}
        {j.handoff_count > 0 && (
          <span title={`${j.handoff_count} handoff(s) — the resume chain between agents`} className="text-sky-300/80">
            <Icon name="link" size={11} className="inline -mt-px" /> {j.handoff_count}
          </span>
        )}
        {j.code_change && <CodeBadge s={j.code_change.status} />}
        <span className="ml-auto font-mono text-zinc-500">
          ${(j.cost_usd || 0).toFixed(2)} · {Math.max(1, Math.round((j.tokens_in + j.tokens_out) / 1000))}k tok
        </span>
      </div>
    </Link>
  );
}
