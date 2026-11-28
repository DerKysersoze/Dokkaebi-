"use client";

import { FINGERPRINT_TONE, PHASE_TONE } from "../../lib/phases";

const KIND_LABEL: Record<string, string> = {
  intake: "intake",
  work: "work",
  note: "note",
  blocker: "blocker",
  decision: "decide",
  handoff: "handoff",
  artifacts: "artifacts",
  system: "system",
  result: "result",
};

/**
 * Phase fingerprint — the *shape* of the workflow as ordered phase runs
 * (precomputed server-side, kept at O(1) per event; docs/workflow-job-cards.md).
 * Two cards with the same status can read completely differently:
 *
 *   debug:    intake ▸ work ▸ blocker ▸ decide ▸ result
 *   writing:  intake ▸ work ▸ note ▸ work ▸ result
 */
export function PhaseStrip({
  fingerprint,
  status,
  title,
}: {
  fingerprint: { kind: string; n: number }[];
  status?: string;
  title?: string;
}) {
  if (!fingerprint || fingerprint.length === 0) return null;
  const total = fingerprint.reduce((a, e) => a + (e.n || 0), 0);
  const failed = status === "failed";

  return (
    <div
      className="flex min-w-0 items-stretch gap-[3px]"
      title={title || `${fingerprint.length} phases · ${total} events — the shape of this job's workflow`}
    >
      {fingerprint.map((e, i) => {
        // a failed close reads red, a successful one green — mirrors derivePhases
        const tone =
          e.kind === "result" ? (failed ? "rose" : "em") : FINGERPRINT_TONE[e.kind] || "zinc";
        const t = PHASE_TONE[tone] || PHASE_TONE.zinc;
        const w = 52 + Math.min(88, (e.n / Math.max(1, total)) * 300);
        return (
          <span
            key={i}
            className={`inline-flex min-w-0 shrink items-center gap-1 overflow-hidden rounded-[5px] border border-zinc-800/80 px-1.5 py-[3px] ${t.chip}`}
            style={{ width: `${w}px` }}
          >
            <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${t.dot}`} />
            <span className={`truncate font-mono text-[9.5px] leading-none ${t.text}`}>
              {KIND_LABEL[e.kind] || e.kind}
              <span className="text-zinc-600"> {e.n}</span>
            </span>
          </span>
        );
      })}
    </div>
  );
}
