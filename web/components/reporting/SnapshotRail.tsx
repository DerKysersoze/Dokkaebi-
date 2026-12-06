"use client";

/**
 * SnapshotRail — the layout-A right rail (dashboard mockup v3.6):
 *  · Project snapshot — a compact stat block for the selected project (the
 *    board-duplicate job cards are gone from this surface; this is the at-a-glance
 *    substitute), and
 *  · "How reporting works" — the delegation chain stated ONCE, in plain language
 *    (review finding P1 #6 — the jargon wall was repeated per card).
 *
 * Sticky below the context bar (the page publishes --ctxh for the offset).
 */
import Link from "next/link";
import type { Job, ProjectListItem, ReportFeedEntry } from "../../lib/api";

const CHAIN = [
  "Dokkaebi files the request — a feed entry + a hidden, surface-scoped session.",
  "Your MCP agent picks it up — same connection you already use.",
  "The agent's model summarizes the project's full record for your timeframe.",
  "The session is tracked — events, tokens, cost (auditable, hidden from the board).",
  "The summary arrives here — fed into the project's feed, append-only.",
];

function fmtTok(n: number): string {
  if (n >= 1000) return (n / 1000).toFixed(n >= 10000 ? 0 : 1) + "k";
  return String(n);
}
function fmtDate(v: string | null): string {
  if (!v) return "—";
  const d = new Date(/([zZ]|[+-]\d{2}:?\d{2})$/.test(v) ? v : v.replace(" ", "T") + "Z");
  if (isNaN(d.getTime())) return "—";
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
}

type Props = { project: ProjectListItem | null; jobs: Job[]; feed: ReportFeedEntry[] };

export function SnapshotRail({ project, jobs, feed }: Props) {
  if (!project) {
    return (
      <div className="rounded-xl border border-dashed border-zinc-800 p-4 text-[11.5px] text-zinc-600">
        pick a project above to see its snapshot.
      </div>
    );
  }

  const active = jobs.filter((j) => j.status === "active").length;
  const fed = feed.filter((e) => e.state === "fed").length;
  const bad = feed.filter((e) => e.state === "stalled" || e.state === "failed").length;

  // "This week" — tokens/cost of the project's jobs touched in the last 7 days
  // (the shell job list is the only token source on this surface).
  const weekAgo = Date.now() - 7 * 86400_000;
  let weekIn = 0, weekOut = 0, weekCost = 0;
  for (const j of jobs) {
    const t = Date.parse(/([zZ]|[+-]\d{2}:?\d{2})$/.test(j.updated_at) ? j.updated_at : j.updated_at.replace(" ", "T") + "Z");
    if (!isNaN(t) && t >= weekAgo) {
      weekIn += j.tokens_in || 0;
      weekOut += j.tokens_out || 0;
      weekCost += j.cost_usd || 0;
    }
  }

  const owner = project.members.find((m) => m.role === "owner");
  const others = project.members.filter((m) => m.role !== "owner");

  const Row = ({ k, children }: { k: string; children: React.ReactNode }) => (
    <div className="flex items-baseline gap-2 border-b border-dashed border-zinc-800/70 py-1.5 text-[12px] last:border-b-0">
      <span className="w-[74px] flex-none text-[10px] font-bold uppercase tracking-wide text-zinc-600">{k}</span>
      <span className="min-w-0 text-zinc-300">{children}</span>
    </div>
  );

  return (
    <>
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/55 p-3.5">
        <h3 className="mb-1.5 text-[13px] font-bold text-zinc-100">Project snapshot</h3>
        <Row k="Jobs">
          {project.job_count} <span className="text-zinc-600">· {active} active</span>
        </Row>
        <Row k="Summaries">
          {fed} ready{bad ? <> <span className="text-amber-300">· {bad} needs attention</span></> : null}
        </Row>
        <Row k="This week">
          {fmtTok(weekIn + weekOut)} tok <span className="text-zinc-600">· ${weekCost.toFixed(2)}</span>
        </Row>
        <Row k="Members">
          <span className="flex flex-wrap items-center gap-1">
            {owner && (
              <span
                title={`${owner.username} · owner`}
                className="flex h-[19px] w-[19px] items-center justify-center rounded-full border border-cyan-400/70 bg-zinc-950/70 text-[9.5px] font-bold uppercase text-cyan-100 shadow-[0_0_6px_rgba(34,211,238,.3)]"
              >
                {(owner.username[0] || "?").toUpperCase()}
              </span>
            )}
            {others.slice(0, 4).map((m) => (
              <span
                key={m.username}
                title={`${m.username} · member`}
                className="flex h-[19px] w-[19px] items-center justify-center rounded-full border border-zinc-800 bg-zinc-950/70 text-[9.5px] font-bold uppercase text-zinc-400"
              >
                {(m.username[0] || "?").toUpperCase()}
              </span>
            ))}
            {project.members.length > 5 && <span className="text-[10.5px] text-zinc-600">+{project.members.length - 5}</span>}
          </span>
        </Row>
        <Row k="Project">
          <span className="text-zinc-500">
            created {fmtDate(project.created_at)}
            {(project.archived || project.delivered) ? ` · ${project.delivered ? "delivered" : "archived"}` : ""}
          </span>
        </Row>
        <div className="mt-2.5">
          <Link
            href={`/?project=${encodeURIComponent(project.name)}`}
            className="inline-flex items-center gap-1 rounded-lg border border-zinc-700 px-2.5 py-1 text-[11.5px] text-zinc-300 hover:border-zinc-500 hover:text-zinc-100"
          >
            Open on the board →
          </Link>
        </div>
      </div>

      <div className="rounded-xl border border-zinc-800 bg-zinc-900/55 p-3.5">
        <h3 className="mb-1.5 text-[13px] font-bold text-zinc-100">How reporting works</h3>
        <p className="text-[11.5px] leading-relaxed text-zinc-400">
          You pick a timeframe — <b className="font-semibold text-zinc-200">your own MCP agent</b> writes the summary
          and feeds it back here. Each run is tracked as a hidden session you can audit from the job view.
        </p>
        <details className="group mt-2">
          <summary className="cursor-pointer list-none text-[11.5px] font-semibold text-cyan-300 hover:underline">
            See the 5 steps <span className="inline-block transition-transform group-open:rotate-90">▸</span>
          </summary>
          <ol className="mt-2 flex list-none flex-col gap-1.5 [counter-reset:ch]">
            {CHAIN.map((c, i) => (
              <li key={i} className="flex items-start gap-2 text-[11.5px] text-zinc-400 [counter-increment:ch]">
                <span className="flex h-5 w-5 flex-none items-center justify-center rounded-md border border-zinc-800 bg-zinc-950/70 text-[10.5px] font-bold text-zinc-500 before:content-[counter(ch)]" />
                <span className="pt-px">{c}</span>
              </li>
            ))}
          </ol>
        </details>
      </div>
    </>
  );
}