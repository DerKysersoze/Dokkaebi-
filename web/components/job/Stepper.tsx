"use client";

import { PHASE_TONE, type Phase } from "../../lib/phases";

/**
 * Phase stepper — "∗ all" first (the whole job as one stream), then the
 * derived phases with tone dots. Mirrors proposal C.
 */
export function Stepper({
  phases,
  selected,
  onSelect,
  totalEvents,
}: {
  phases: Phase[];
  selected: string;
  onSelect: (id: string) => void;
  totalEvents: number;
}) {
  const stepCls = (on: boolean, dashed = false) =>
    `relative flex w-full items-baseline gap-2.5 rounded-[9px] border px-2.5 py-2 text-left transition-colors ${
      dashed ? "border-dashed " : ""
    }${on ? "border-zinc-700 bg-zinc-900/70" : "border-transparent hover:bg-zinc-900/40"}`;
  const nodeCls = (on: boolean, dot: string) =>
    `absolute -left-[26px] top-1/2 h-3 w-3 -translate-y-1/2 rounded-full border-2 border-zinc-950 ${dot} ${
      on ? "ring-2 ring-sky-500/40" : ""
    }`;

  return (
    <ol className="ml-2.5 mt-3 flex flex-col gap-0.5 border-l-2 border-zinc-800 pl-[18px]">
      <li>
        <button onClick={() => onSelect("all")} className={stepCls(selected === "all", true)} title="show every event, in order">
          <span className={nodeCls(selected === "all", "bg-zinc-600")} />
          <span className="font-mono text-[13px] leading-none text-zinc-400">∗</span>
          <span className={`text-[13.5px] font-medium ${selected === "all" ? "text-zinc-100" : "text-zinc-300"}`}>all</span>
          <span className="ml-auto font-mono text-[10.5px] text-zinc-600">{totalEvents}</span>
        </button>
      </li>
      {phases.map((p, i) => {
        const on = selected === p.id;
        const tone = PHASE_TONE[p.tone] || PHASE_TONE.zinc;
        return (
          <li key={p.id}>
            <button onClick={() => onSelect(p.id)} className={stepCls(on)}>
              <span className={nodeCls(on, tone.dot)} />
              <span className="font-mono text-[11px] text-zinc-600">{String(i + 1).padStart(2, "0")}</span>
              <span className={`text-[13.5px] font-medium ${on ? "text-zinc-100" : "text-zinc-300"}`}>{p.label}</span>
              <span className="ml-auto font-mono text-[10.5px] text-zinc-600">{p.seqs.length}</span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}
