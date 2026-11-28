import { Fragment } from "react";
import Link from "next/link";
import type { MCPSession, MCPSessionCall } from "../../lib/api";
import { useShell } from "../AppShell";
import { dur, fmt, inputCls, short, SectionError } from "./ui";

export type ConnectionsCounts = { total: number; live: number; ended: number; hidden: number };

export function JobLink({ jobId }: { jobId: string | null }) {
  const { jobs } = useShell(); // shared board data — no extra fetch
  if (!jobId) return <span className="text-[11px] text-zinc-600">— linked</span>;
  const job = jobs.find((j) => j.id === jobId);
  if (!job) return <span className="text-[11px] text-zinc-600">— linked (not on your board)</span>;
  const t = job.task.length > 44 ? job.task.slice(0, 44) + "…" : job.task;
  return (
    <Link href={`/job/${job.id}`} title={job.task} className="text-[11.5px] text-sky-300/80 hover:text-sky-200">
      → {t}
    </Link>
  );
}

export function ConnectionsPanel({
  sessions, counts, stateF, onStateChange, clientQ, onClientQChange, showHidden, onShowHiddenChange,
  callLogs, callsBusyId, onToggleCalls, onToggleHide, error,
}: {
  sessions: MCPSession[];
  counts: ConnectionsCounts;
  stateF: "all" | "live" | "ended";
  onStateChange: (id: "all" | "live" | "ended") => void;
  clientQ: string;
  onClientQChange: (q: string) => void;
  showHidden: boolean;
  onShowHiddenChange: (v: boolean) => void;
  callLogs: Record<string, MCPSessionCall[]>;
  callsBusyId: string | null;
  onToggleCalls: (s: MCPSession) => void;
  onToggleHide: (s: MCPSession) => void;
  error?: string;
}) {
  return (
    <section id="connections" className="mb-9 scroll-mt-6">
      <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Connections · MCP sessions</span>
      <h2 className="mt-1.5 mb-1 text-[15px] font-semibold text-zinc-100">Every client handshake, in one place</h2>
      <p className="mb-3 text-[11.5px] leading-snug text-zinc-500">
        Recorded automatically on connect — no agent cooperation needed. Orphans used to clutter the Unsorted folder; they live here now. Hidden rows are suppressed but never deleted.
      </p>

      <div className="mb-2.5 flex flex-wrap items-center gap-1.5">
        {(
          [
            ["all", `All · ${counts.total}`],
            ["live", `● Live · ${counts.live}`],
            ["ended", `Ended · ${counts.ended}`],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            onClick={() => onStateChange(id)}
            className={`rounded-md border px-2.5 py-1 text-[11px] transition-colors ${
              stateF === id
                ? "border-zinc-200 bg-zinc-100 font-medium text-zinc-950"
                : "border-zinc-700 text-zinc-400 hover:border-zinc-500 hover:text-zinc-200"
            }`}
          >
            {label}
          </button>
        ))}
        <input
          value={clientQ}
          onChange={(e) => onClientQChange(e.target.value)}
          placeholder="filter by client…"
          className={`ml-auto w-[180px] ${inputCls}`}
        />
      </div>

      {counts.hidden > 0 && (
        <label className="mb-2 flex cursor-pointer items-center gap-1.5 text-[11px] text-zinc-500">
          <input type="checkbox" checked={showHidden} onChange={(e) => onShowHiddenChange(e.target.checked)} />
          show {counts.hidden} hidden session{counts.hidden === 1 ? "" : "s"} (suppressed, not deleted)
        </label>
      )}

      <div className="overflow-hidden rounded-xl border border-zinc-800 bg-zinc-950/60">
        <table className="w-full text-left text-[12.5px]">
          <thead>
            <tr className="border-b border-zinc-800/80 text-[10px] uppercase tracking-wider text-zinc-600">
              <th className="px-3 py-2 font-semibold">client</th>
              <th className="px-3 py-2 font-semibold">transport</th>
              <th className="px-3 py-2 font-semibold">window</th>
              <th className="px-3 py-2 text-right font-semibold">calls / errors</th>
              <th className="hidden px-3 py-2 font-semibold md:table-cell">first job</th>
              <th className="w-[84px] px-3 py-2" />
            </tr>
          </thead>
          <tbody>
            {sessions.map((s) => {
              const live = !s.ended_at;
              const calls = callLogs[s.id];
              return (
                <Fragment key={s.id}>
                  <tr className="border-b border-zinc-800/40 hover:bg-zinc-900/50">
                    <td className="px-3 py-2.5 align-middle">
                      <span className={`mr-1.5 inline-block h-1.5 w-1.5 rounded-full ${live ? "animate-pulse bg-emerald-400" : s.hidden ? "" : "bg-zinc-600"} ${s.hidden ? "invisible" : ""}`} />
                      <span className={`font-semibold ${s.hidden ? "text-zinc-500 line-through decoration-zinc-700" : "text-zinc-100"}`}>
                        {s.client_name || "unknown client"}
                      </span>{" "}
                      <span className="font-mono text-[11px] text-zinc-600">
                        v{s.client_version || "?"} · <span title={s.id}>{short(s.id)}</span>
                      </span>
                    </td>
                    <td className="px-3 py-2.5 align-middle">
                      <span className="rounded border border-zinc-700 bg-zinc-950 px-1.5 py-px text-[10.5px] text-zinc-400">{s.transport}</span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 align-middle text-zinc-400">
                      {fmt(s.started_at)} →{" "}
                      {live ? (
                        <b className="text-[11.5px] text-emerald-300">live now</b>
                      ) : (
                        <>
                          <span>{fmt(s.ended_at)}</span>{" "}
                          <span className="text-zinc-600">({dur(s.started_at, s.ended_at)})</span>
                        </>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right align-middle tabular-nums">
                      <b className="text-zinc-200">{s.tool_calls}</b>{" "}
                      <span className="text-zinc-600">/</span>{" "}
                      <span className={s.errors > 0 ? "font-semibold text-rose-300" : "text-zinc-500"}>{s.errors}</span>
                    </td>
                    <td className="hidden px-3 py-2.5 align-middle md:table-cell">
                      {s.orphan ? (
                        <span className="text-[11px] text-zinc-600">{live ? "— none yet" : "— orphan"}</span>
                      ) : (
                        <JobLink jobId={s.first_job_id} />
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right align-middle">
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          onClick={() => onToggleCalls(s)}
                          disabled={callsBusyId === s.id}
                          title="expand — every observed MCP message on this connection (P1 call log)"
                          className={`rounded-md border px-2 py-1 text-[11px] transition-colors disabled:opacity-50 ${
                            calls
                              ? "border-zinc-300 bg-zinc-100 font-medium text-zinc-950"
                              : "border-zinc-700 text-zinc-400 hover:border-zinc-500 hover:text-zinc-200"
                          }`}
                        >
                          {callsBusyId === s.id ? "…" : calls ? "log ✓" : "log"}
                        </button>
                        <button
                          onClick={() => onToggleHide(s)}
                          title={s.hidden ? "unhide — show this connection again" : "hide — suppress in console & board strip (never deletes)"}
                          className="rounded-md border border-zinc-700 px-2 py-1 text-[11px] text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200"
                        >
                          {s.hidden ? "unhide" : "hide"}
                        </button>
                      </div>
                    </td>
                  </tr>
                  {calls && (
                    <tr className="border-b border-zinc-800/40 bg-zinc-950">
                      <td colSpan={6} className="px-3 py-2.5">
                        <div className="space-y-1">
                          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">
                            observed calls — latest {calls.length} on this connection
                          </span>
                          {calls.map((c) => (
                            <div key={c.id} className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1 font-mono text-[11px]">
                              <span className="text-zinc-600">{c.created_at ? new Date(c.created_at).toLocaleTimeString() : "—"}</span>
                              <span className={`rounded border px-1 text-[10px] ${c.is_error ? "border-rose-500/40 bg-rose-500/10 text-rose-300" : "border-zinc-700 text-zinc-400"}`}>
                                {c.method}
                              </span>
                              {c.tool_name && <span className="text-sky-300/80">{c.tool_name}</span>}
                              {c.is_error ? <b className="text-rose-300">error</b> : null}
                              <span className="text-zinc-600">{c.duration_ms}ms</span>
                              {c.args_digest && (
                                <span className="max-w-[72ch] truncate text-zinc-500" title={c.args_digest}>
                                  {c.args_digest}
                                </span>
                              )}
                            </div>
                          ))}
                          {calls.length === 0 && (
                            <p className="text-[11px] italic text-zinc-600">
                              no calls recorded yet — P1 call logging covers connections made after the server update.
                            </p>
                          )}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
            {sessions.length === 0 && (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[12px] italic text-zinc-600">
                  no connections match — they'll land here the next time a client connects.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <SectionError msg={error} />
    </section>
  );
}
