"use client";

import type { Ev } from "../../lib/api";
import { Diff } from "../ui";
import { Icon } from "../chrome/icons";

/* ---------- type badge (icon + label, colored per event type) ---------- */
const BADGE: Record<string, string> = {
  system: "text-zinc-400 border-zinc-700/80",
  progress: "text-emerald-400 border-emerald-500/30",
  decision: "text-sky-400 border-sky-500/30",
  tool_call: "text-violet-400 border-violet-500/30",
  artifact: "text-amber-400 border-amber-500/30",
  error: "text-rose-400 border-rose-500/30",
  handoff: "text-sky-300 border-sky-500/30",
  note: "text-zinc-300 border-zinc-700/80",
  message: "text-sky-200 border-sky-500/40",
};
const ICON: Record<string, string> = {
  system: "◈",
  progress: "▸",
  decision: "◆",
  tool_call: "sliders",
  artifact: "▣",
  error: "✕",
  handoff: "⇄",
  note: "▹",
  message: "message",
};

export function TypeBadge({ type }: { type: string }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${BADGE[type] || BADGE.system}`}
    >
      {ICON[type] === "sliders" || ICON[type] === "message" ? (
        <Icon name={ICON[type]} size={11} />
      ) : (
        <span className="text-[11px]">{ICON[type] || "◈"}</span>
      )}
      {type}
    </span>
  );
}

/* ---------- facts: render event.data as human key→value rows ---------- */
const FACT_LABELS: Record<string, string> = {
  root_cause: "Root cause",
  api_port: "API port",
  tools_discovered: "Tools discovered",
  symptom: "Symptom",
  why_failed: "Why it failed",
  blocked_paths: "Blocked paths",
  artifact: "Artifact",
  why: "Why",
  status: "Status",
  tools: "Tools",
  smoke_call: "Smoke call",
  evidence: "Evidence",
  tables_cleared: "Tables cleared",
  fresh_user: "Fresh user",
  token_rotated: "Token rotated",
  error: "Error",
};
const FACT_SKIP = new Set(["task", "repo", "branch", "diff", "diff_truncated", "role"]);

function FactValue({ v }: { v: unknown }) {
  if (Array.isArray(v))
    return (
      <span className="flex flex-wrap items-center gap-1.5">
        {v.map((x, i) =>
          /[/\\]/.test(String(x)) ? (
            <span key={i} className="font-mono text-[11.5px] text-zinc-400">{String(x)}</span>
          ) : (
            <span key={i} className="rounded border border-zinc-800 bg-zinc-950 px-1 py-px font-mono text-[11px] text-zinc-300">
              {String(x)}
            </span>
          )
        )}
      </span>
    );
  if (v === true) return <span>yes</span>;
  if (v === false) return <span>no</span>;
  return (
    <span className="rounded border border-zinc-800 bg-zinc-950 px-1 py-px font-mono text-[11px] text-zinc-300">{String(v)}</span>
  );
}

export function Facts({ data }: { data: unknown }) {
  if (!data || typeof data !== "object") return null;
  const rows = Object.entries(data as Record<string, unknown>).filter(
    ([k, v]) => !FACT_SKIP.has(k) && v !== null && v !== undefined && v !== ""
  );
  if (!rows.length) return null;
  return (
    <div className="mt-2.5 grid gap-1.5 border-t border-dashed border-zinc-800/70 pt-2.5">
      {rows.map(([k, v]) => (
        <div key={k} className="flex gap-2.5 text-[12.5px]">
          <span className="w-32 shrink-0 text-[10.5px] font-semibold uppercase tracking-wide text-zinc-500">
            {FACT_LABELS[k] || k.replace(/_/g, " ")}
          </span>
          <span className="min-w-0 [overflow-wrap:anywhere] text-zinc-300">
            <FactValue v={v} />
          </span>
        </div>
      ))}
    </div>
  );
}

/* ---------- one event ---------- */
function clock(iso: string) {
  try {
    return new Date(iso).toLocaleTimeString([], { hour12: false });
  } catch {
    return "";
  }
}

export function EventCard({ ev, showDiff = false }: { ev: Ev; showDiff?: boolean }) {
  const hasDiff = typeof ev.data?.diff === "string";

  // P2 conversation mirror — a chat-bubble lane instead of an event card.
  if (ev.type === "message") {
    const assistant = ev.data?.role === "assistant";
    return (
      <div className={assistant ? "flex justify-end" : "flex justify-start"}>
        <article
          className={`max-w-[85%] rounded-[10px] border px-3.5 py-2.5 ${
            assistant
              ? "rounded-tr-sm border-emerald-500/25 bg-emerald-500/[0.06]"
              : "rounded-tl-sm border-zinc-700/70 bg-zinc-900/70"
          }`}
        >
          <div className="mb-1 flex items-center gap-2">
            <span className={`text-[10px] font-bold uppercase tracking-wider ${assistant ? "text-emerald-300" : "text-zinc-400"}`}>
              {assistant ? "assistant" : ev.data?.role || "user"}
            </span>
            <span className="font-mono text-[10.5px] text-zinc-600">#{ev.seq}</span>
            <span className="text-[10.5px] text-zinc-600" title={new Date(ev.at).toLocaleString()}>
              {clock(ev.at)}
            </span>
          </div>
          <div className="whitespace-pre-wrap [overflow-wrap:anywhere] text-[13.5px] leading-[1.65] text-zinc-200">{ev.text}</div>
        </article>
      </div>
    );
  }

  return (
    <article className="rounded-[10px] border border-zinc-800/70 bg-zinc-950/50 px-3.5 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[11px] text-zinc-600">#{ev.seq}</span>
        <TypeBadge type={ev.type} />
        <span className="ml-auto text-[11px] text-zinc-600" title={new Date(ev.at).toLocaleString()}>
          {clock(ev.at)}
        </span>
      </div>
      <div className="mt-2 text-[13.5px] leading-[1.65] text-zinc-300">{ev.text}</div>
      <Facts data={ev.data} />
      {hasDiff && showDiff && (
        <div className="mt-2.5">
          <Diff text={(ev.data as any).diff} />
        </div>
      )}
      <details className="mt-2">
        <summary className="cursor-pointer select-none text-[11.5px] text-zinc-600 hover:text-zinc-400">
          raw data (JSON)
        </summary>
        <pre className="mt-1.5 max-h-70 overflow-auto rounded-lg border border-zinc-800 bg-zinc-950/80 p-2.5 font-mono text-[11px] leading-relaxed text-zinc-500">
          {JSON.stringify(ev.data || {}, null, 2)}
        </pre>
      </details>
    </article>
  );
}
