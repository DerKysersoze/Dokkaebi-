"use client";

/**
 * ReportFeed — the new append-only report feed (docs/reporting-area-plan.md §6),
 * scoped to one project (decision 1). The mockup's right column: the feed-scope
 * chip, in-flight entries (live) on top, then the fed-in entries — provenance,
 * headline, the agent's kv details, the meta strip, and "view full record ↗".
 *
 * Append-only: the feed has no delete endpoint and this column has no delete
 * affordance (the same construction as the project-summary archive).
 */
import { useEffect, useState } from "react";
import type { JobDetail, Me, ProjectListItem, ReportFeedEntry } from "../../lib/api";
import { api } from "../../lib/api";
import { ago } from "../ui";
import { InFlightEntry } from "./InFlightEntry";
import { Icon } from "../chrome/icons";

/** The agent's `details` is a free dict ({done, in_progress, next, risks}); be
    generous — render whatever keys exist, in order, with any value type. */
function detailsObj(d: ReportFeedEntry["details"]): Record<string, unknown> | null {
  if (!d) return null;
  if (typeof d === "string") {
    try {
      const p = JSON.parse(d);
      return p && typeof p === "object" && !Array.isArray(p) ? (p as Record<string, unknown>) : null;
    } catch {
      return null;
    }
  }
  return d;
}

const KV_LABEL: Record<string, string> = { in_progress: "in flight" };

function fmtTok(n: number | null | undefined): string {
  if (n == null) return "—";
  if (n >= 1000) return (n / 1000).toFixed(n >= 10000 ? 0 : 1) + "k";
  return String(n);
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** Same UTC contract as ReportWindow.serverTime: the server serializes
    offset-less (naive = UTC) ISO; JS would otherwise parse it as local and
    shift the displayed dates by the timezone offset. */
function serverTime(v: string): Date {
  const s = v.trim();
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(s);
  return new Date(hasZone ? s : s.replace(" ", "T") + "Z");
}
function rangeLabel(e: ReportFeedEntry): string {
  if (!e.range_from || !e.range_to) return "—";
  const f = serverTime(e.range_from), t = serverTime(e.range_to);
  const fm = MONTHS[f.getMonth()] + " " + f.getDate();
  const tm = MONTHS[t.getMonth()] + " " + t.getDate();
  return `${fm} → ${tm}`;
}

const STATE_META: Record<string, { label: string; cls: string; dot: string; pulse?: boolean }> = {
  requested: { label: "awaiting agent…", cls: "border-cyan-400/50 bg-cyan-400/10 text-cyan-100", dot: "bg-cyan-400", pulse: true },
  in_progress: { label: "summarizing…", cls: "border-cyan-400/50 bg-cyan-400/10 text-cyan-100", dot: "bg-cyan-400", pulse: true },
  fed: { label: "fed in", cls: "border-cyan-400/40 bg-cyan-400/10 text-cyan-300", dot: "bg-cyan-400" },
  failed: { label: "failed", cls: "border-rose-400/40 bg-rose-500/10 text-rose-300", dot: "bg-rose-400" },
  stalled: { label: "stalled", cls: "border-amber-400/40 bg-amber-500/10 text-amber-300", dot: "bg-amber-400" },
};

type Props = {
  project: ProjectListItem;
  feed: ReportFeedEntry[] | null; // null = loading
  feedErr: string;
  me: Me | null;
  flashId: string | null; // the entry that just flipped to fed (flash + toast on the page)
  onViewRecord: (e: ReportFeedEntry) => void; // "view full record ↗"
  onRetry?: (e: ReportFeedEntry) => void; // stalled → "start a new request to retry" (opens the report window)
};

export function ReportFeed({ project, feed, feedErr, me, flashId, onViewRecord, onRetry }: Props) {
  const entries = feed || [];
  const inflight = entries.filter((e) => e.state === "requested" || e.state === "in_progress");
  const settled = entries.filter((e) => e.state !== "requested" && e.state !== "in_progress");

  // In-flight rows need the producing job's live state. The job is
  // surface-scoped (hidden from the board list by design), so it is fetched
  // directly by id — `get_job` is deliberately unfiltered (auditable).
  const [jobs, setJobs] = useState<Record<string, JobDetail | null>>({});
  const jobIds = inflight.map((e) => e.producing_job_id || "").filter(Boolean).join(",");
  useEffect(() => {
    if (!jobIds) return;
    let live = true;
    (async () => {
      const next: Record<string, JobDetail | null> = {};
      await Promise.all(
        jobIds.split(",").map(async (id) => {
          try {
            next[id] = await api.job(id);
          } catch {
            next[id] = null;
          }
        }),
      );
      if (live) setJobs(next);
    })();
    return () => {
      live = false;
    };
    // re-run on every feed refresh — the WS tick re-pulls the feed (page), and
    // this keeps the in-flight tokens/stepper current (decision 2: live)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobIds, feed]);

  const agentName = (e: ReportFeedEntry) => me?.agents.find((a) => a.id === e.agent_id)?.name || null;

  function fedEntry(e: ReportFeedEntry) {
    const meta = STATE_META[e.state] || STATE_META.fed;
    const details = detailsObj(e.details);
    const agent = agentName(e) || "your MCP agent";
    return (
      <div key={e.id} className={`rounded-xl border border-zinc-800 bg-zinc-900/55 p-3.5 transition-all ${flashId === e.id ? "report-flash" : ""}`}>
        {/* head — status pill · hidden-from-board badge · when */}
        <div className="mb-2.5 flex flex-wrap items-center gap-2">
          <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-[2.5px] text-[10.5px] font-bold tracking-wide ${meta.cls}`}>
            <span className={`h-[7px] w-[7px] rounded-full ${meta.dot} ${meta.pulse ? "animate-pulse" : ""}`} />
            {meta.label}
          </span>
          <span
            title="the producing job is hidden from the work board — it lives here only"
            className="rounded-md border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wide text-emerald-300"
          >
            hidden from work board
          </span>
          <span className="ml-auto text-[10.5px] text-zinc-600">{e.fed_at ? `${ago(e.fed_at)} · fed` : ago(e.created_at)}</span>
        </div>

        {/* provenance — agent · model · session */}
        <div className="mb-3 flex flex-wrap gap-1.5">
          <span className="inline-flex items-center gap-1 rounded-md border border-zinc-800 bg-zinc-950/70 px-2 py-[2.5px] text-[10px] text-zinc-500">
            <Icon name="bot" size={11} /> <b className="font-semibold text-cyan-100">{agent}</b> · your MCP agent
          </span>
          {e.model && (
            <span className="inline-flex items-center gap-1 rounded-md border border-zinc-800 bg-zinc-950/70 px-2 py-[2.5px] text-[10px] text-zinc-500">
              model <b className="font-semibold text-zinc-300">{e.model}</b>
            </span>
          )}
          <span className="inline-flex items-center gap-1 rounded-md border border-zinc-800 bg-zinc-950/70 px-2 py-[2.5px] text-[10px] text-zinc-500">
            session <b className="font-mono font-semibold text-zinc-300">job·{(e.producing_job_id || "").slice(0, 8)}</b>
          </span>
        </div>

        {/* stalled (phase 4) — the worker reaper closed it: explain + the retry path */}
        {e.state === "stalled" ? (
          <div className="mb-2.5 rounded-lg border border-amber-500/30 bg-amber-500/5 p-2.5 text-[11.5px] leading-relaxed text-amber-200/90">
            <b className="font-semibold">stalled</b> — no agent activity past the 1 h threshold, so the worker reaper closed the request (nothing was fed in).
            <div className="mt-1.5 flex flex-wrap items-center gap-2">
              {onRetry ? (
                <button
                  onClick={() => onRetry(e)}
                  className="rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/20"
                >
                  start a new request to retry ↺
                </button>
              ) : (
                <span className="text-zinc-500">start a new request to retry</span>
              )}
            </div>
          </div>
        ) : e.headline ? (
          <h3 className="mb-2 text-[14px] font-semibold leading-relaxed text-zinc-100">{e.headline}</h3>
        ) : (
          <div className="mb-2 text-[12px] italic text-zinc-600">no summary yet — the request was {e.state}</div>
        )}

        {/* the agent's kv details — whatever keys it chose (done / in flight / next / risks) */}
        {details &&
          Object.entries(details).map(([k, v]) => (
            <div key={k} className="my-[3px] flex gap-2 text-[11.5px]">
              <span className="flex-none text-zinc-600" style={{ flexBasis: "74px" }}>
                {KV_LABEL[k] || k}
              </span>
              <span className="min-w-0 text-zinc-300">{typeof v === "string" ? v : JSON.stringify(v)}</span>
            </div>
          ))}

        {/* meta strip — range · level · tokens · cost */}
        <div className="mt-3 flex flex-wrap gap-x-3.5 gap-y-1 border-t border-dashed border-zinc-800 pt-2.5 text-[10.5px] text-zinc-600">
          <span>
            range <b className="font-semibold text-zinc-500">{rangeLabel(e)}</b>
          </span>
          <span>
            level <b className="font-semibold text-zinc-500">{e.level}</b>
          </span>
          <span>
            tok <b className="font-semibold text-zinc-500">{fmtTok(e.tokens_in)}→{fmtTok(e.tokens_out)}</b>
          </span>
          {e.cost_usd != null && e.cost_usd > 0 && (
            <span>
              cost <b className="font-semibold text-zinc-500">${e.cost_usd.toFixed(2)}</b>
            </span>
          )}
        </div>

        {/* view the archived ludicrous record (report.js template) */}
        {e.source_report_id && (
          <button
            onClick={() => onViewRecord(e)}
            className="mt-2.5 inline-flex items-center gap-1 text-[11.5px] font-semibold text-cyan-300 hover:underline"
          >
            view full record ({e.level}) ↗
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      {/* section head */}
      <div className="flex flex-wrap items-center gap-2.5">
        <h2 className="text-[15px] font-bold text-zinc-100">Report feed</h2>
        <span className="rounded-md border border-cyan-400/40 bg-cyan-400/10 px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wide text-cyan-300">
          new store
        </span>
        <span className="ml-auto text-[12px] text-zinc-600">append-only · no delete</span>
      </div>

      {/* feed scope — the feed is per-project (decision 1) */}
      <div className="flex flex-wrap items-center gap-2 text-[11.5px] text-zinc-600">
        <span className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-400/35 bg-cyan-400/10 px-2.5 py-1 font-semibold text-zinc-300">
          <span className="flex h-3.5 w-3.5 items-center justify-center rounded-full border border-cyan-400/40 bg-[#0e2a33] text-[8.5px] font-bold text-cyan-100">
            {(project.name[0] || "?").toUpperCase()}
          </span>
          {project.name}
        </span>
        <span>per-project · fed in by your MCP agent</span>
      </div>

      {feedErr && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-[11.5px] text-rose-300">{feedErr}</div>
      )}

      {feed === null && !feedErr && <div className="text-[11.5px] text-zinc-600">loading the feed…</div>}

      {feed !== null && entries.length === 0 && !feedErr && (
        <div className="rounded-xl border border-dashed border-zinc-800 p-4 text-center text-[11.5px] leading-relaxed text-zinc-600">
          no summaries fed yet — start an <b className="text-zinc-400">AI summary report</b> for this project
          <br />
          and your MCP agent will feed it in here.
        </div>
      )}

      {/* in-flight entries first (newest first), then the settled feed */}
      {inflight.map((e) => (
        <InFlightEntry
          key={e.id}
          entry={e}
          job={e.producing_job_id ? jobs[e.producing_job_id] ?? null : null}
          agentName={agentName(e)}
          flash={flashId === e.id}
        />
      ))}
      {settled.map(fedEntry)}
    </div>
  );
}
