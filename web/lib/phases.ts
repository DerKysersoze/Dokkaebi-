import type { Ev } from "./api";

export type PhaseTone = "zinc" | "em" | "sky" | "rose" | "amber" | "violet";

export type Phase = {
  id: string;
  kind: "intake" | "work" | "note" | "blocker" | "decision" | "handoff" | "artifacts" | "result" | "system" | "talk";
  label: string;
  tone: PhaseTone;
  seqs: number[];
  summary: string;
};

/**
 * Tailwind tone classes (literal strings — required for Tailwind's scanner).
 */
export const PHASE_TONE: Record<PhaseTone, { dot: string; text: string; band: string; chip: string }> = {
  zinc: { dot: "bg-zinc-500", text: "text-zinc-400", band: "bg-zinc-600", chip: "bg-zinc-800/60" },
  em: { dot: "bg-emerald-500", text: "text-emerald-400", band: "bg-emerald-500", chip: "bg-emerald-500/10" },
  sky: { dot: "bg-sky-500", text: "text-sky-400", band: "bg-sky-500", chip: "bg-sky-500/10" },
  rose: { dot: "bg-rose-500", text: "text-rose-400", band: "bg-rose-500", chip: "bg-rose-500/10" },
  amber: { dot: "bg-amber-500", text: "text-amber-400", band: "bg-amber-500", chip: "bg-amber-500/10" },
  violet: { dot: "bg-violet-500", text: "text-violet-400", band: "bg-violet-500", chip: "bg-violet-500/10" },
};

/** Event types that mark "the agent started doing work". */
const WORKISH = new Set(["progress", "tool_call", "decision", "error", "artifact", "handoff"]);

const BASE: Record<string, { label: string; tone: PhaseTone }> = {
  intake: { label: "Intake", tone: "zinc" },
  work: { label: "Work", tone: "em" },
  note: { label: "Note", tone: "zinc" },
  blocker: { label: "Blocker", tone: "rose" },
  decision: { label: "Decision", tone: "sky" },
  handoff: { label: "Handoff", tone: "sky" },
  artifacts: { label: "Artifacts", tone: "amber" },
  system: { label: "System", tone: "zinc" },
};

/** Fingerprint (board card) kind → tone; `result` is status-colored by the renderer. */
export const FINGERPRINT_TONE: Record<string, PhaseTone> = {
  intake: "zinc",
  work: "em",
  note: "zinc",
  blocker: "rose",
  decision: "sky",
  handoff: "sky",
  artifacts: "amber",
  system: "zinc",
  result: "em",
};

function firstSentence(t: string): string {
  const s = (t || "").trim();
  if (!s) return "";
  const cut = s.indexOf(". ", 40);
  const out = cut > 0 ? s.slice(0, cut + 1) : s;
  return out.length > 200 ? out.slice(0, 197) + "…" : out;
}

function summarize(evs: Ev[]): string {
  // prefer the first substantive (non-system) event
  const pick = evs.find((e) => e.type !== "system") || evs[0];
  return pick ? firstSentence(pick.text) : "";
}

function dataHasKey(evs: Ev[], key: string): boolean {
  return evs.some((e) => e.data && Object.keys(e.data).includes(key));
}

/**
 * Derive readable phases from a job's event stream — no LLM required.
 *
 * Generic scheme (deterministic):
 *   intake    — leading system/note events before any work (job start + user report)
 *   work      — runs of progress / tool_call / note
 *   blocker   — runs of error
 *   decision  — runs of decision
 *   handoff   — runs of handoff
 *   artifacts — runs of artifact
 *   result    — trailing system (job close)
 *
 * Work runs get richer labels when the logged data says so (see the logging
 * spec in docs/mockups/job-detail/README.md):
 *   - a work run whose events carry `root_cause`            → "Diagnosis"
 *   - the last work run, carrying `status`/`smoke_call`/…  → "Verification"
 * A trailing note run right before the close reads as "Cleanup" (amber).
 * Anything else stays a neutral "Work"/"Note".
 */
export function derivePhases(events: Ev[], status: string): Phase[] {
  // P2 conversation mirrors are context, not work shape — the job page gives them a
  // dedicated leading "Conversation" phase (web/app/job/[id]/page.tsx). The server-side
  // fingerprint skips them too (core/service.py _append_event) so both stay in agreement.
  const evs = events.filter((e) => e.type !== "message");
  if (!evs.length) return [];

  // 1. classify every event
  const kinds = evs.map((e, i) => {
    if (e.type === "error") return "blocker";
    if (e.type === "decision") return "decision";
    if (e.type === "handoff") return "handoff";
    if (e.type === "artifact") return "artifacts";
    if (e.type === "system") {
      if (i === 0) return "intake";
      if (i === events.length - 1) return "result";
      return "system";
    }
    if (e.type === "note") {
      const workBefore = evs.slice(0, i).some((x) => WORKISH.has(x.type));
      return workBefore ? "note" : "intake";
    }
    return "work";
  });

  // 2. merge consecutive same-kind events into runs
  type Run = { kind: string; seqs: number[] };
  const runs: Run[] = [];
  evs.forEach((e, i) => {
    const k = kinds[i];
    const last = runs[runs.length - 1];
    if (last && last.kind === k) last.seqs.push(e.seq);
    else runs.push({ kind: k, seqs: [e.seq] });
  });

  // a final "artifact → close" pair reads as one Result phase (the deliverable
  // and its completion) — matches the approved mockup layout
  if (runs.length >= 2 && runs[runs.length - 2].kind === "artifacts" && runs[runs.length - 1].kind === "result") {
    const a = runs[runs.length - 2];
    runs[runs.length - 1].seqs = [...a.seqs, ...runs[runs.length - 1].seqs];
    runs.splice(runs.length - 2, 1);
  }

  const bySeq = new Map(evs.map((e) => [e.seq, e]));
  const evsOf = (r: Run) => r.seqs.map((s) => bySeq.get(s)!).filter(Boolean);

  // 3. label + tone each run
  const lastWorkIdx = runs.map((r) => r.kind).lastIndexOf("work");
  const phases: Phase[] = runs.map((r, i) => {
    let base = BASE[r.kind] || BASE.system;
    if (r.kind === "result") base = { label: "Result", tone: status === "failed" ? "rose" : "em" };

    // richer work labels from logged data
    if (r.kind === "work") {
      const evs = evsOf(r);
      if (dataHasKey(evs, "root_cause")) base = { label: "Diagnosis", tone: "em" };
      else if (i === lastWorkIdx && (dataHasKey(evs, "smoke_call") || dataHasKey(evs, "status") || dataHasKey(evs, "evidence")))
        base = { label: "Verification", tone: "em" };
    }
    // trailing note right before the close = cleanup
    if (r.kind === "note") {
      const next = runs[i + 1];
      const prev = runs[i - 1];
      if (next && (next.kind === "result" || next.kind === "artifacts") && prev && prev.kind !== "intake")
        base = { label: "Cleanup", tone: "amber" };
    }

    const count = runs.slice(0, i + 1).filter((x) => x.kind === r.kind).length;
    return {
      id: r.kind === "intake" || r.kind === "result" ? r.kind : `${r.kind}-${count}`,
      kind: r.kind as Phase["kind"],
      label: base.label,
      tone: base.tone,
      seqs: r.seqs,
      summary: summarize(evsOf(r)),
    };
  });

  return phases;
}

export function phaseEvents(phase: Phase, events: Ev[]): Ev[] {
  return phase.seqs.map((s) => events.find((e) => e.seq === s)).filter((e): e is Ev => !!e);
}

export function phaseArtifacts(phase: Phase, events: Ev[]): Ev[] {
  return phaseEvents(phase, events).filter((e) => typeof e.data?.diff === "string");
}
