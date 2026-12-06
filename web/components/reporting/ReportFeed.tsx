"use client";

/**
 * ReportFeed — the append-only report feed, scoped to one project (decision 1),
 * rendered layout-A "feed-first" (dashboard mockup v3.6): the feed is the hero
 * column, not a 340px rail (review finding P0 #2).
 *
 * Structure (mockup renderFeedA):
 *  · "In progress" group — live in-flight entries (requested / in_progress),
 *    each with the producing job's live stepper (InFlightEntry).
 *  · Today / This week / Earlier — collapsible time groups of settled entries;
 *    the most recent fed summary renders as the hero card.
 *  · plain-language states (P1 #6): "summary ready", not "fed in"; the
 *    jargon ("hidden from work board", "new store", "append-only") is stated
 *    once in the rail's help card, not repeated per card.
 *
 * Append-only: the feed has no delete endpoint and this column has no delete
 * affordance. The agent's `details` is a free dict — render whatever keys exist.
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

/** Time group for a settled entry (mockup's e.when): today / week / earlier. */
function groupOf(e: ReportFeedEntry): "today" | "week" | "earlier" {
  const v = e.fed_at || e.created_at;
  if (!v) return "earlier";
  const d = serverTime(v);
  if (isNaN(d.getTime())) return "earlier";
  const now = new Date();
  if (
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate()
  )
    return "today";
  return (now.getTime() - d.getTime()) / 86400_000 <= 7 ? "week" : "earlier";
}

// Plain-language state labels (P1 #6) — the jargon lives in the rail's help card.
const STATE_META: Record<string, { label: string; cls: string; dot: string; pulse?: boolean }> = {
  requested: { label: "waiting for agent…", cls: "border-cyan-400/50 bg-cyan-400/10 text-cyan-100", dot: "bg-cyan-400", pulse: true },
  in_progress: { label: "summarizing…", cls: "border-cyan-400/50 bg-cyan-400/10 text-cyan-100", dot: "bg-cyan-400", pulse: true },
  fed: { label: "summary ready", cls: "border-emerald-400/40 bg-emerald-400/10 text-emerald-300", dot: "bg-emerald-400" },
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
  onRetry?: (e: ReportFeedEntry) => void; // stalled → retry (opens the report window)
  onCta?: () => void; // empty-state CTA → open the report window
};

export function ReportFeed({ project, feed, feedErr, me, flashId, onViewRecord, onRetry, onCta }: Props) {
  const entries = feed || [];
  const inflight = entries.filter((e) => e.state === "requested" || e.state === "in_progress");
  const settled = entries.filter((e) => e.state !== "requested" && e.state !== "in_progress");

  const [detailsOpen, setDetailsOpen] = useState<Record<string, boolean>>({});
  const [groupsCollapsed, setGroupsCollapsed] = useState<Record<string, boolean>>({});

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

  // hero = the most recent fed summary (visual priority, mockup fedCard(e, hero))
  const latestFedId = settled
    .filter((e) => e.state === "fed")
    .sort((a, b) => (b.fed_at || b.created_at).localeCompare(a.fed_at || a.created_at))[0]?.id;

  function fedEntry(e: ReportFeedEntry, hero: boolean) {
    const meta = STATE_META[e.state] || STATE_META.fed;
    const details = detailsObj(e.details);
    const agent = agentName(e) || "your MCP agent";
    const open = !!detailsOpen[e.id];
    return (
      <div
        key={e.id}
        className={`rounded-xl border p-3.5 transition-all ${
          hero
            ? "border-cyan-400/40 bg-gradient-to-b from-cyan-950/40 to-zinc-900/50 shadow-[0_0_0_3px_rgba(34,211,238,.05)]"
            : "border-zinc-800 bg-zinc-900/55"
        } ${flashId === e.id ? "report-flash" : ""}`}
      >
        {/* head — plain-language state · when */}
        <div className="mb-2.5 flex flex-wrap items-center gap-2">
          <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-[2.5px] text-[10.5px] font-bold tracking-wide ${meta.cls}`}>
            <span className={`h-[7px] w-[7px] rounded-full ${meta.dot} ${meta.pulse ? "animate-pulse" : ""}`} />
            {meta.label}
          </span>
          <span className="ml-auto text-[10.5px] text-zinc-600">{e.fed_at ? `${ago(e.fed_at)}` : ago(e.created_at)}</span>
        </div>

        {/* headline */}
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
          <h3 className={`mb-2 font-semibold leading-relaxed text-zinc-100 ${hero ? "text-[15px]" : "text-[14px]"}`}>{e.headline}</h3>
        ) : (
          <div className="mb-2 text-[12px] italic text-zinc-600">no summary yet — the request was {e.state}</div>
        )}

        {/* the agent's kv details — behind a toggle (mockup "▸ details") */}
        {details && Object.keys(details).length > 0 && (
          <div className="mb-1">
            <button
              onClick={() => setDetailsOpen((p) => ({ ...p, [e.id]: !p[e.id] }))}
              className="text-[11.5px] font-semibold text-cyan-300 hover:underline"
            >
              {open ? "▾ hide details" : "▸ details"}
            </button>
            {open && (
              <div className="mt-1.5 flex flex-col gap-[3px]">
                {Object.entries(details).map(([k, v]) => (
                  <div key={k} className="flex gap-2 text-[11.5px]">
                    <span className="flex-none text-zinc-600" style={{ flexBasis: "74px" }}>
                      {KV_LABEL[k] || k.replace(/_/g, " ")}
                    </span>
                    <span className="min-w-0 text-zinc-300">{typeof v === "string" ? v : JSON.stringify(v)}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* meta strip — range · by agent · tokens (provenance condensed to one line) */}
        <div className="mt-2.5 flex flex-wrap gap-x-3.5 gap-y-1 border-t border-dashed border-zinc-800 pt-2.5 text-[10.5px] text-zinc-600">
          <span>
            range <b className="font-semibold text-zinc-500">{rangeLabel(e)}</b>
          </span>
          <span>
            by <b className="font-semibold text-zinc-500">{agent}</b>
            {e.model ? <> · <b className="font-semibold text-zinc-500">{e.model}</b></> : null}
          </span>
          <span>
            <b className="font-semibold text-zinc-500">{fmtTok(e.tokens_in)}→{fmtTok(e.tokens_out)}</b> tok
          </span>
          {e.cost_usd != null && e.cost_usd > 0 && (
            <span>
              cost <b className="font-semibold text-zinc-500">${e.cost_usd.toFixed(2)}</b>
            </span>
          )}
          {e.source_report_id && (
            <button onClick={() => onViewRecord(e)} className="ml-auto font-semibold text-cyan-300 hover:underline">
              view full record ↗
            </button>
          )}
        </div>
      </div>
    );
  }

  // time groups (Today / This week / Earlier), newest first within each
  const groups: { key: string; label: string; items: ReportFeedEntry[] }[] = [
    { key: "today", label: "Today", items: [] },
    { key: "week", label: "This week", items: [] },
    { key: "earlier", label: "Earlier", items: [] },
  ];
  for (const e of settled) groups.find((g) => g.key === groupOf(e))!.items.push(e);
  for (const g of groups) g.items.sort((a, b) => (b.fed_at || b.created_at).localeCompare(a.fed_at || a.created_at));

  const GroupHead = ({ label, count, gkey }: { label: string; count: number; gkey?: string }) => {
    const collapsed = gkey ? !!groupsCollapsed[gkey] : false;
    return (
      <button
        onClick={gkey ? () => setGroupsCollapsed((p) => ({ ...p, [gkey]: !p[gkey] })) : undefined}
        className={`mt-4 mb-2 flex items-center gap-2 ${gkey ? "cursor-pointer select-none" : "cursor-default"} first:mt-0`}
      >
        <span className="text-[11px] font-extrabold uppercase tracking-[0.1em] text-zinc-500 hover:text-zinc-300">{label}</span>
        <span className="rounded-full border border-zinc-800 bg-zinc-950/70 px-2 text-[11px] text-zinc-500">{count}</span>
        {gkey && <span className="ml-auto text-[11px] text-zinc-600">{collapsed ? "▸ show" : "▾ hide"}</span>}
      </button>
    );
  };

  return (
    <div className="flex flex-col">
      {feedErr && <div className="mb-3 rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-[11.5px] text-rose-300">{feedErr}</div>}

      {feed === null && !feedErr && (
        <div className="flex flex-col gap-2.5" aria-busy>
          {[0, 1].map((i) => (
            <div key={i} className="rounded-xl border border-zinc-800 bg-zinc-900/55 p-3.5">
              <div className="mb-2 h-3 w-1/3 animate-pulse rounded bg-zinc-800" />
              <div className="mb-1.5 h-4 w-3/4 animate-pulse rounded bg-zinc-800" />
              <div className="h-3 w-1/2 animate-pulse rounded bg-zinc-800" />
            </div>
          ))}
        </div>
      )}

      {feed !== null && entries.length === 0 && !feedErr && (
        <div className="rounded-xl border border-dashed border-zinc-800 p-6 text-center">
          <h3 className="text-[14px] font-semibold text-zinc-200">No summaries yet for {project.name}</h3>
          <p className="mx-auto mt-1 max-w-[380px] text-[12px] leading-relaxed text-zinc-500">
            Pick a timeframe and your MCP agent will write one — it lands right here.
          </p>
          {onCta && (
            <button
              onClick={onCta}
              className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-cyan-400/50 bg-gradient-to-b from-cyan-800 to-cyan-700 px-3.5 py-2 text-[12.5px] font-semibold text-cyan-50 shadow-[0_4px_18px_rgba(34,211,238,.18)] hover:brightness-110"
            >
              <Icon name="sparkles" size={13} /> Create the first AI summary
            </button>
          )}
        </div>
      )}

      {inflight.length > 0 && (
        <>
          <GroupHead label="In progress" count={inflight.length} />
          <div className="flex flex-col gap-2.5">
            {inflight.map((e) => (
              <InFlightEntry
                key={e.id}
                entry={e}
                job={e.producing_job_id ? jobs[e.producing_job_id] ?? null : null}
                agentName={agentName(e)}
                flash={flashId === e.id}
              />
            ))}
          </div>
        </>
      )}

      {groups.map((g) =>
        g.items.length ? (
          <div key={g.key}>
            <GroupHead label={g.label} count={g.items.length} gkey={g.key} />
            {!groupsCollapsed[g.key] && <div className="flex flex-col gap-2.5">{g.items.map((e) => fedEntry(e, e.id === latestFedId))}</div>}
          </div>
        ) : null,
      )}
    </div>
  );
}

