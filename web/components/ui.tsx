"use client";

import { useEffect } from "react";
import Markdown from "react-markdown";
import { wsUrl } from "../lib/api";
import { TONE_BADGE, WORKFLOW_META } from "../lib/workflows";

export const STATUS: Record<string, { dot: string; ring: string; text: string }> = {
  active: { dot: "bg-emerald-400", ring: "border-emerald-500/40", text: "text-emerald-300" },
  handoff: { dot: "bg-sky-400", ring: "border-sky-500/40", text: "text-sky-300" },
  paused: { dot: "bg-zinc-400", ring: "border-zinc-600/50", text: "text-zinc-300" },
  completed: { dot: "bg-emerald-500", ring: "border-emerald-600/40", text: "text-emerald-400" },
  failed: { dot: "bg-rose-400", ring: "border-rose-500/40", text: "text-rose-300" },
};

export const EVENT_META: Record<string, { icon: string; cls: string }> = {
  system: { icon: "◈", cls: "text-zinc-400" },
  progress: { icon: "▸", cls: "text-emerald-400" },
  decision: { icon: "◆", cls: "text-sky-400" },
  tool_call: { icon: "⚙", cls: "text-violet-400" },
  artifact: { icon: "▣", cls: "text-amber-400" },
  error: { icon: "✕", cls: "text-rose-400" },
  handoff: { icon: "⇄", cls: "text-sky-300" },
  note: { icon: "▹", cls: "text-zinc-400" },
};

export function ago(iso: string | null | undefined): string {
  if (!iso) return "";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 5) return "just now";
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export function ProviderTag({ p, m }: { p: string; m: string }) {
  const style =
    p === "anthropic"
      ? "text-orange-300 border-orange-500/30"
      : p === "openai"
        ? "text-teal-300 border-teal-500/30"
        : "text-zinc-400 border-zinc-600/50";
  return (
    <span className={`shrink-0 rounded border px-1.5 py-px text-[10px] ${style}`}>
      {p}{m ? ` · ${m}` : ""}
    </span>
  );
}

export function CodeBadge({ s }: { s: string }) {
  const map: Record<string, string> = {
    ready: "text-sky-300 border-sky-500/30",
    approved: "text-emerald-300 border-emerald-500/30",
    changes_requested: "text-amber-300 border-amber-500/30",
    rejected: "text-rose-300 border-rose-500/30",
    closed: "text-zinc-400 border-zinc-600/50",
  };
  return <span className={`rounded border px-1.5 py-px text-[10px] ${map[s] || map.ready}`}>code · {s.replace("_", " ")}</span>;
}

export function WorkflowBadge({ type, title }: { type: string | null; title?: string }) {
  const meta = WORKFLOW_META[type || "custom"] || WORKFLOW_META.custom;
  return (
    <span
      title={title || `kind of work: ${meta.label}`}
      className={`shrink-0 rounded border px-1.5 py-px text-[10px] font-medium ${TONE_BADGE[meta.tone] || TONE_BADGE.zinc}`}
    >
      {meta.icon} {meta.label}
    </span>
  );
}

export function Bar({ value, active, label }: { value: number; active: boolean; label?: string | null }) {
  if (!label) {
    return (
      <div className="h-1 w-full overflow-hidden rounded bg-zinc-800">
        <div
          className={`h-full rounded transition-all ${active ? "bg-emerald-400" : "bg-zinc-500"}`}
          style={{ width: `${Math.max(2, value)}%` }}
        />
      </div>
    );
  }
  // count-based progress (research/writing/ops/…): the number is the story, the bar is garnish
  return (
    <div className="flex items-center gap-2">
      <div className="h-1 min-w-0 flex-1 overflow-hidden rounded bg-zinc-800">
        <div
          className={`h-full rounded transition-all ${active ? "bg-emerald-400" : "bg-zinc-500"}`}
          style={{ width: `${Math.max(2, value)}%` }}
        />
      </div>
      <span className="shrink-0 font-mono text-[10.5px] text-zinc-400">{label}</span>
    </div>
  );
}

export function Md({ text }: { text: string }) {
  return (
    <div className="md text-sm text-zinc-300">
      <Markdown>{text || ""}</Markdown>
    </div>
  );
}

export function Diff({ text }: { text: string }) {
  const lines = (text || "").split("\n");
  return (
    <pre className="overflow-x-auto rounded-lg border border-zinc-800 bg-zinc-900/60 p-2 font-mono text-[12.5px] leading-5">
      {lines.map((l, i) => {
        const cls =
          l.startsWith("+++") || l.startsWith("---") || l.startsWith("@@")
            ? "bg-sky-500/10 text-sky-300"
            : l.startsWith("+")
              ? "bg-emerald-500/10 text-emerald-300"
              : l.startsWith("-")
                ? "bg-rose-500/10 text-rose-300"
                : "text-zinc-500";
        return (
          <div key={i} className={`px-2 ${cls}`}>
            {l || " "}
          </div>
        );
      })}
    </pre>
  );
}

/** Subscribe to the live event feed; debounce refreshes. */
export function useLive(onTick: () => void, active: boolean) {
  useEffect(() => {
    if (!active) return;
    let ws: WebSocket | null = null;
    let t: any = null;
    const connect = () => {
      ws = new WebSocket(wsUrl());
      ws.onmessage = () => {
        clearTimeout(t);
        t = setTimeout(onTick, 400);
      };
      ws.onclose = () => setTimeout(connect, 2500);
    };
    connect();
    return () => {
      try { ws?.close(); } catch {}
      clearTimeout(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active]);
}
