"use client";

import { useState } from "react";
import Link from "next/link";
import { api, MCPSession, MCPSessionCall } from "../../lib/api";
import { useShell } from "../AppShell";
import { ago } from "../ui";

const t = (iso: string) =>
  new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });

/** Chat sessions as cards (Proposal A) — first-class board objects, replacing the
 * glance strip. A session card shows the connection's identity, window, call
 * counts, its linked job (if any), and an expandable per-call log. The Admin
 * console (Connections) keeps the full log, filters, and hide — never deletes. */
export function ChatSessions({
  sessions,
  visible,
  limit,
}: {
  sessions: MCPSession[];
  visible: boolean;
  limit: number;
}) {
  const { jobs } = useShell();
  const [openId, setOpenId] = useState<string | null>(null);
  const [log, setLog] = useState<MCPSessionCall[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [logErr, setLogErr] = useState("");

  if (!visible) return null;
  const list = sessions.slice(0, limit);

  async function toggle(s: MCPSession) {
    if (openId === s.id) {
      setOpenId(null);
      setLog(null);
      return;
    }
    setOpenId(s.id);
    setLog(null);
    setLogErr("");
    setBusy(true);
    try {
      const r = await api.sessionCalls(s.id, 100); // re-fetch on open — a live session's log grows
      setLog(r.calls);
    } catch (e: any) {
      setLogErr(e.message || "couldn't load the call log");
    }
    setBusy(false);
  }

  return (
    <section className="mt-4">
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="flex items-baseline gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
            Chat sessions
          </span>
          <span className="text-[11px] text-zinc-600">
            recorded automatically on connect · {limit} most recent
          </span>
        </div>
        <Link
          href="/admin#connections"
          title="full connection log — filters, hide"
          className="text-[11px] text-sky-300/80 hover:text-sky-200"
        >
          admin console →
        </Link>
      </div>

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4 2xl:grid-cols-5">
        {list.map((s) => (
          <SessionCard
            key={s.id}
            s={s}
            open={openId === s.id}
            busy={busy}
            log={openId === s.id ? log : null}
            logErr={logErr}
            onToggle={toggle}
            job={s.first_job_id ? jobs.find((j) => j.id === s.first_job_id) : null}
          />
        ))}
      </div>

      {list.length === 0 && (
        <div className="rounded-xl border border-dashed border-zinc-800 px-4 py-8 text-center text-sm text-zinc-500">
          No chat sessions yet — the moment a client (LM Studio, Claude Desktop, …) connects,
          its session card appears here.
        </div>
      )}
    </section>
  );
}

function SessionCard({
  s,
  open,
  busy,
  log,
  logErr,
  onToggle,
  job,
}: {
  s: MCPSession;
  open: boolean;
  busy: boolean;
  log: MCPSessionCall[] | null;
  logErr: string;
  onToggle: (s: MCPSession) => void;
  job: { id: string; task: string } | null | undefined;
}) {
  const live = !s.ended_at;
  return (
    <div
      className={`flex flex-col gap-2.5 rounded-xl border bg-zinc-900/50 p-4 ${
        live ? "border-emerald-500/40" : "border-zinc-800"
      }`}
    >
      {/* head — identity · live state · age */}
      <div className="flex items-center justify-between gap-2">
        <span className="flex min-w-0 items-center gap-2" title={s.client_name || "unknown client"}>
          <span
            className={`h-2 w-2 shrink-0 rounded-full ${live ? "animate-pulse bg-emerald-400" : "bg-zinc-600"}`}
          />
          <span className="truncate text-[15px] font-semibold text-zinc-100">
            {s.client_name || "unknown client"}
          </span>
        </span>
        <span className="flex shrink-0 items-center gap-1.5 whitespace-nowrap text-[11px]">
          <span className={live ? "text-emerald-300" : "text-zinc-500"}>{live ? "live" : "ended"}</span>
          <span className="text-zinc-600">·</span>
          <span className="text-zinc-500">{ago(s.last_activity_at)}</span>
        </span>
      </div>

      {/* meta — transport · version · window */}
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-zinc-500">
        <span className="rounded border border-zinc-700 px-1.5 py-px text-[10.5px]">{s.transport}</span>
        {s.client_version && <span className="font-mono">v{s.client_version}</span>}
        <span>
          {t(s.started_at)} → {s.ended_at ? t(s.ended_at) : "now"}
        </span>
      </div>

      {/* calls · linked job */}
      <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 text-xs">
        <span className="tabular-nums text-zinc-400">
          <b className="text-zinc-200">{s.tool_calls}</b> call{s.tool_calls === 1 ? "" : "s"}
          {s.errors > 0 && <span className="font-semibold text-rose-300"> · {s.errors} errors</span>}
        </span>
        {job ? (
          <Link
            href={`/job/${job.id}`}
            title={job.task}
            className="max-w-full truncate text-[11.5px] text-sky-300/80 hover:text-sky-200"
          >
            → {job.task.length > 40 ? job.task.slice(0, 40) + "…" : job.task}
          </Link>
        ) : (
          <span className="text-[11px] text-zinc-600">no job linked</span>
        )}
      </div>

      {/* expandable call log — the per-call review detail (P1) */}
      <button
        onClick={() => onToggle(s)}
        disabled={busy}
        title="expand — every observed MCP message on this connection"
        className={`self-start rounded-md border px-2 py-1 text-[11px] transition-colors disabled:opacity-50 ${
          open
            ? "border-zinc-300 bg-zinc-100 font-medium text-zinc-950"
            : "border-zinc-700 text-zinc-400 hover:border-zinc-500 hover:text-zinc-200"
        }`}
      >
        {busy ? "loading…" : open ? "hide call log" : "call log"}
      </button>

      {open &&
        (logErr ? (
          <p className="text-[11px] text-rose-300">{logErr}</p>
        ) : log ? (
          <div className="space-y-1.5 border-t border-zinc-800/60 pt-2.5">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">
              observed calls — latest {log.length}
            </span>
            <div className="max-h-64 space-y-1 overflow-y-auto pr-1 [scrollbar-width:thin]">
              {log.map((c) => (
                <div key={c.id} className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1 font-mono text-[11px]">
                  <span className="text-zinc-600">
                    {c.created_at ? new Date(c.created_at).toLocaleTimeString() : "—"}
                  </span>
                  <span
                    className={`rounded border px-1 text-[10px] ${
                      c.is_error
                        ? "border-rose-500/40 bg-rose-500/10 text-rose-300"
                        : "border-zinc-700 text-zinc-400"
                    }`}
                  >
                    {c.method}
                  </span>
                  {c.tool_name && <span className="text-sky-300/80">{c.tool_name}</span>}
                  {c.is_error ? <b className="text-rose-300">error</b> : null}
                  <span className="text-zinc-600">{c.duration_ms}ms</span>
                  {c.args_digest && (
                    <span className="max-w-[64ch] truncate text-zinc-500" title={c.args_digest}>
                      {c.args_digest}
                    </span>
                  )}
                </div>
              ))}
            </div>
            {log.length === 0 && (
              <p className="text-[11px] italic text-zinc-600">no calls recorded on this connection yet.</p>
            )}
          </div>
        ) : null)}
    </div>
  );
}
