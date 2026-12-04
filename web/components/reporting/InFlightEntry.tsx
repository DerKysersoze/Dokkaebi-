"use client";

/**
 * InFlightEntry — a live in-flight row of the report feed (the mockup's
 * "live in-flight entry", docs/mockups/reporting-area/index.html): status
 * pill · "hidden from work board" badge · provenance · the 1–5 chain
 * stepper · live status + tokens.
 *
 * The stepper is derived from the producing job (the feed row carries its id):
 * the job is surface-scoped (`surface="reporting"`), so it is EXCLUDED from
 * the board list by design — its state comes from the job-detail fetch
 * (`api.job`, deliberately unfiltered), not from the shell's jobs array.
 *
 *   requested            → step 1 doing (agent hasn't picked the request up)
 *   in_progress, no work → step 3 doing (agent received it, summarizing)
 *   in_progress, work    → step 4 doing (session logged, awaiting feed-in)
 *   fed                  → the row re-renders as a fed entry (ReportFeed)
 */
import type { JobDetail, ReportFeedEntry } from "../../lib/api";
import { ago } from "../ui";
import { Icon } from "../chrome/icons";

type Props = {
  entry: ReportFeedEntry;
  job: JobDetail | null; // the producing job (or null while the fetch is pending)
  agentName: string | null; // resolved agent name (me.agents or the job's agent)
  flash?: boolean; // the summary just arrived — flash the flip (mockup .flash)
};

const STEP_TITLES = [
  "Dokkaebi sent the request to your MCP connection",
  "Your MCP agent received it (same surface, same token)",
  "The LLM is summarizing the Ludicrous record",
  "Session created + logged — tokens + cost recorded",
  "Summary pulled from the log → fed to the dashboard",
];

export function InFlightEntry({ entry, job, agentName, flash }: Props) {
  const inProgress = entry.state === "in_progress";
  const hasWork = !!(
    job &&
    ((job.events && job.events.length > 0) || (job.tokens_in || 0) > 0 || (job.tokens_out || 0) > 0 || (job.progress || 0) > 0)
  );
  const step = !inProgress ? 1 : hasWork ? 4 : 3;
  const label = !inProgress
    ? "Dokkaebi → waiting for your MCP agent to pick up the request…"
    : hasWork
      ? "Session created + logged — waiting for the summary to be fed back…"
      : "Your MCP agent is summarizing the Ludicrous record…";
  const tokIn = job?.tokens_in || 0;
  const tokOut = job?.tokens_out || 0;
  const model = job?.agent ? `${job.agent.provider}:${job.agent.model || "unknown"}` : entry.model || "…";
  const agent = agentName || (job?.agent?.name ? job.agent.name : "your MCP agent");

  function node(i: number) {
    const done = i < step;
    const doing = i === step;
    const cls = done
      ? "border-emerald-500/50 bg-emerald-500/10 text-emerald-300"
      : doing
        ? "border-cyan-400/60 bg-cyan-400/10 text-cyan-100 shadow-[0_0_0_4px_rgba(34,211,238,.08)]"
        : "border-zinc-800 bg-zinc-900/70 text-zinc-600";
    return (
      <span
        title={STEP_TITLES[i - 1]}
        className={`relative z-[2] flex h-[26px] w-[26px] flex-none items-center justify-center rounded-lg border text-[11px] font-bold transition-all ${cls}`}
      >
        {doing ? (
          <span className="h-2.5 w-2.5 animate-spin rounded-full border-2 border-cyan-400/25 border-t-cyan-400" />
        ) : (
          i
        )}
      </span>
    );
  }

  return (
    <div
      className={`rounded-xl border bg-zinc-900/55 p-3.5 transition-all ${
        flash ? "report-flash border-cyan-400/50" : "border-cyan-400/40 shadow-[0_0_0_3px_rgba(34,211,238,.06)]"
      }`}
    >
      {/* head — status pill · hidden-from-board badge · when */}
      <div className="mb-2.5 flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-400/50 bg-cyan-400/10 px-2.5 py-[2.5px] text-[10.5px] font-bold tracking-wide text-cyan-100">
          <span className="h-[7px] w-[7px] animate-pulse rounded-full bg-cyan-400" />
          {inProgress ? "summarizing…" : "awaiting agent…"}
        </span>
        <span
          title="the producing job is hidden from the work board — it lives here only"
          className="rounded-md border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wide text-emerald-300"
        >
          hidden from work board
        </span>
        <span className="ml-auto text-[10.5px] text-zinc-600">{ago(entry.created_at)}</span>
      </div>

      {/* provenance — agent · model · session (the job id is the "session" here) */}
      <div className="mb-3 flex flex-wrap gap-1.5">
        <span className="inline-flex items-center gap-1 rounded-md border border-zinc-800 bg-zinc-950/70 px-2 py-[2.5px] text-[10px] text-zinc-500">
          <Icon name="bot" size={11} /> <b className="font-semibold text-cyan-100">{agent}</b> · your MCP agent
        </span>
        <span className="inline-flex items-center gap-1 rounded-md border border-zinc-800 bg-zinc-950/70 px-2 py-[2.5px] text-[10px] text-zinc-500">
          model <b className="font-semibold text-zinc-300">{model}</b>
        </span>
        <span className="inline-flex items-center gap-1 rounded-md border border-zinc-800 bg-zinc-950/70 px-2 py-[2.5px] text-[10px] text-zinc-500">
          session <b className="font-mono font-semibold text-zinc-300">job·{(entry.producing_job_id || "").slice(0, 8)}</b>
        </span>
      </div>

      {/* the 1–5 chain stepper (derived from the producing job's state) */}
      <div className="my-2.5 flex items-center">
        {[1, 2, 3, 4, 5].map((i) => (
          <span key={i} className="flex flex-1 items-center last:flex-none">
            {node(i)}
            {i < 5 && <span className={`h-[2px] flex-1 ${i < step ? "bg-emerald-500/50" : "bg-zinc-800"}`} />}
          </span>
        ))}
      </div>

      {/* live status + tokens */}
      <div className="flex items-center gap-2 text-[11.5px] text-zinc-400">
        <span className="text-cyan-100">{label}</span>
        <span className="ml-auto font-mono text-[10px] text-zinc-600">
          {tokIn.toLocaleString()} in · {tokOut.toLocaleString()} out
        </span>
      </div>
      <div className="mt-2.5 flex items-center gap-1.5 text-[10.5px] text-zinc-600">
        <Icon name="lock" size={10} className="inline -mt-px" /> producing job is scoped to this surface — it will not appear on the work board
      </div>
    </div>
  );
}
