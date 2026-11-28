"use client";

import { Diff } from "../ui";
import { CopyButton } from "./CopyButton";

/** Diff with file name, +/- stats, copy button and scrollable body. */
export function DiffPanel({ text }: { text: string }) {
  let add = 0;
  let del = 0;
  for (const l of (text || "").split("\n")) {
    if (l.startsWith("+++") || l.startsWith("---") || l.startsWith("@@")) continue;
    if (l.startsWith("+")) add++;
    else if (l.startsWith("-")) del++;
  }
  const file = (text.match(/^diff --git a\/\S+ b\/(\S+)/m) || [])[1] || "";
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-2.5">
        {file && <span className="font-mono text-xs text-zinc-300">{file}</span>}
        <span className="text-[11px]">
          <span className="font-semibold text-emerald-400">+{add}</span>{" "}
          <span className="font-semibold text-rose-400">−{del}</span>
        </span>
        <span className="flex-1" />
        <CopyButton
          text={text}
          label="copy diff"
          className="rounded-lg border border-zinc-800 bg-transparent px-2.5 py-1 text-[11px] text-zinc-400 hover:border-zinc-600 hover:text-zinc-200"
        />
      </div>
      <div className="max-h-[420px] overflow-auto">
        <Diff text={text} />
      </div>
    </div>
  );
}
