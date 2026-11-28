/**
 * Client mirror of `core/workflows.py` (taxonomy only — derivation runs
 * server-side and arrives as `work_type` / `fingerprint` / `facts` /
 * `outcome` on every job view). Keep in sync with the Python source.
 */

export type WorkflowMeta = { label: string; icon: string; tone: string };

export const WORKFLOW_META: Record<string, WorkflowMeta> = {
  code: { label: "Code", icon: "</>", tone: "em" },
  debug: { label: "Debug", icon: "⌗", tone: "rose" },
  research: { label: "Research", icon: "⌕", tone: "sky" },
  writing: { label: "Writing", icon: "✎", tone: "amber" },
  data: { label: "Data", icon: "▤", tone: "violet" },
  ops: { label: "Ops", icon: "⚙", tone: "amber" },
  review: { label: "Review", icon: "✓", tone: "sky" },
  support: { label: "Support", icon: "✉", tone: "zinc" },
  planning: { label: "Planning", icon: "◈", tone: "zinc" },
  custom: { label: "Custom", icon: "•", tone: "zinc" },
};

/** Tone → accent hex (the PANEL map of docs/mockups/job-card/variant-c-editorial.html). */
export const TONE_COLOR: Record<string, string> = {
  em: "#34d399",
  rose: "#fb7185",
  sky: "#38bdf8",
  amber: "#fbbf24",
  violet: "#a78bfa",
  zinc: "#a1a1aa",
};

/** Tailwind badge classes per tone (literal strings — required for Tailwind's scanner). */
export const TONE_BADGE: Record<string, string> = {
  em: "border-emerald-500/30 text-emerald-300 bg-emerald-500/5",
  rose: "border-rose-500/30 text-rose-300 bg-rose-500/5",
  sky: "border-sky-500/30 text-sky-300 bg-sky-500/5",
  amber: "border-amber-500/30 text-amber-300 bg-amber-500/5",
  violet: "border-violet-500/30 text-violet-300 bg-violet-500/5",
  zinc: "border-zinc-600/50 text-zinc-400 bg-zinc-800/30",
};
