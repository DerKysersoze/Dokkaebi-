"use client";

import type { ReactNode } from "react";
import type { Ev } from "../../lib/api";
import { PHASE_TONE, phaseArtifacts, phaseEvents, type Phase } from "../../lib/phases";
import { CopyButton } from "./CopyButton";
import { DiffPanel } from "./DiffPanel";
import { EventCard } from "./EventCard";

const navBtn =
  "rounded-lg border border-zinc-800 bg-transparent px-2.5 py-1 text-[11px] text-zinc-400 hover:border-zinc-600 hover:text-zinc-200";

function phaseMarkdown(number: string, label: string, summary: string, evs: Ev[]): string {
  return (
    `## ${number} · ${label}\n\n${summary}\n\n` +
    evs.map((e) => `### [${e.type}] ${e.text}\n\n${JSON.stringify(e.data || {}, null, 2)}\n`).join("\n")
  );
}

/**
 * Inspector pane — shows one phase (or "all" = the whole job as one stream
 * with phase markers). Mirrors proposal C.
 */
export function Inspector({
  phases,
  events,
  selected,
  onSelect,
  task,
}: {
  phases: Phase[];
  events: Ev[];
  selected: string;
  onSelect: (id: string) => void;
  task: string;
}) {
  const isAll = selected === "all" || phases.length === 0;
  const phase = isAll ? null : phases.find((p) => p.id === selected) || phases[phases.length - 1] || null;
  const evs = phase ? phaseEvents(phase, events) : events;
  const idx = phase ? phases.indexOf(phase) : -1;
  const prev = idx > 0 ? phases[idx - 1] : null;
  const next = idx >= 0 && idx < phases.length - 1 ? phases[idx + 1] : null;

  const tone = PHASE_TONE[isAll ? "sky" : (phase?.tone || "zinc")];
  const number = isAll ? "∗" : String(idx + 1).padStart(2, "0");
  const label = isAll ? "all" : (phase?.label || "");
  const summary = isAll
    ? "Every event in the job, in order — with phase markers. Click a phase on the left to drill into one."
    : (phase?.summary || "");

  // the stream
  let stream: ReactNode[];
  if (isAll) {
    stream = [];
    let lastKind = "";
    for (const e of events) {
      const ph = phases.find((p) => p.seqs.includes(e.seq));
      if (ph && ph.kind !== lastKind) {
        lastKind = ph.kind;
        const t = PHASE_TONE[ph.tone] || PHASE_TONE.zinc;
        stream.push(
          <div key={`div-${ph.id}`} className="flex items-center gap-2 pt-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500">
            <span className={`h-1.5 w-1.5 rounded-full ${t.dot}`} />
            <span className="font-mono text-[10px] text-zinc-600">{String(phases.indexOf(ph) + 1).padStart(2, "0")}</span>
            {ph.label}
            <span className="flex-1 border-t border-dashed border-zinc-800/70" />
          </div>
        );
      }
      stream.push(<EventCard key={e.seq} ev={e} />);
    }
  } else {
    stream = evs.map((e) => <EventCard key={e.seq} ev={e} />);
  }

  const arts = evs.filter((e) => typeof e.data?.diff === "string");
  const md = isAll
    ? `# ${task}\n\n## ∗ all — every event, in order\n\n` +
      events.map((e) => `### [${e.type}] ${e.text}\n\n${JSON.stringify(e.data || {}, null, 2)}\n`).join("\n")
    : phaseMarkdown(number, label, summary, evs);

  return (
    <section className="lg:sticky lg:top-16">
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-5">
        <div className={`-mx-5 -mt-5 mb-3.5 h-[3px] rounded-t-xl ${tone.band}`} />
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="font-mono text-xs text-zinc-500">{number}</span>
          <h2 className="text-[17px] font-semibold text-zinc-100">{label}</h2>
          <span className="rounded-md border border-zinc-800 bg-zinc-950/60 px-2 py-0.5 text-[11px] text-zinc-400">
            {evs.length} event{evs.length !== 1 ? "s" : ""} · {evs.map((e) => "#" + e.seq).join(" ")}
          </span>
          {arts.length > 0 && (
            <span className="rounded-md border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[11px] text-amber-300">
              ▣ artifact
            </span>
          )}
        </div>
        {summary && <p className="mt-2 mb-3.5 text-[13.5px] leading-relaxed text-zinc-400">{summary}</p>}

        <div className="grid gap-2.5">{stream}</div>

        {arts.length > 0 && (
          <div className="mt-2.5 grid gap-2.5">
            {arts.map((a) => (
              <DiffPanel key={`art-${a.seq}`} text={(a.data as any).diff} />
            ))}
          </div>
        )}

        <div className="mt-3.5 flex flex-wrap gap-2 border-t border-dashed border-zinc-800/70 pt-3">
          <CopyButton
            text={md}
            label={isAll ? "copy all as markdown" : "copy phase as markdown"}
            className="rounded-lg border border-zinc-800 bg-transparent px-2.5 py-1 text-[11px] text-zinc-400 hover:border-zinc-600 hover:text-zinc-200"
          />
          <CopyButton
            text={JSON.stringify(evs, null, 2)}
            label={isAll ? "copy all events (JSON)" : "copy phase events (JSON)"}
            className="rounded-lg border border-zinc-800 bg-transparent px-2.5 py-1 text-[11px] text-zinc-400 hover:border-zinc-600 hover:text-zinc-200"
          />
        </div>

        {!isAll && (
          <div className="mt-3.5 flex flex-wrap gap-2">
            <button onClick={() => onSelect("all")} className={navBtn}>
              ∗ all
            </button>
            {prev && (
              <button onClick={() => onSelect(prev.id)} className={navBtn}>
                ← {prev.label}
              </button>
            )}
            {next && (
              <button onClick={() => onSelect(next.id)} className={navBtn}>
                {next.label} →
              </button>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
