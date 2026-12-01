import { Tier } from "./ui";

/**
 * /admin → Reporting template (docs/reporting-area-plan.md, decision 5 —
 * "wired, disabled"; the phase-4 stub).
 *
 * When it LANDS: a user-authored MD that shapes the AI-summary report the
 * same way the skill MD above shapes the agent protocol — its own row, its
 * own append-only revisions, shared with the skill-sets section right here
 * in admin; served to the summarizing agent in the report-request contract;
 * the report window's 🔒 template picker unlocks in the same release.
 *
 * Nothing is stored yet: the `template` column exists on every report_feed
 * row (phase 1) and holds null until then — that column + this locked area
 * ARE the "wired" half of decision 5. Pure UI: no backend, no API calls.
 */
export function ReportingTemplatePanel({ isAdmin }: { isAdmin: boolean }) {
  return (
    <section id="reporting-template" className="mb-7 scroll-mt-6">
      <div className="mb-1 flex flex-wrap items-center gap-2.5">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Reporting template</span>
        <Tier kind="admin" />
        <span
          title="decision 5 (docs/reporting-area-plan.md): wired, disabled — a later phase builds the editor"
          className="rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-px text-[9.5px] font-bold uppercase tracking-wider text-amber-300"
        >
          wired · disabled
        </span>
      </div>
      <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">
        Custom MD for the AI-summary report — the option is wired, the editor ships in a later phase
      </h2>

      <p className="mb-3 rounded-lg border border-dashed border-zinc-800 px-3 py-2 text-[11.5px] leading-relaxed text-zinc-500">
        When it lands, this becomes a user-authored Markdown document that shapes how the AI-summary report is
        presented — served to the summarizing agent like the skill MD above (its own row, its own revisions), shared
        with the skill-sets section here in admin. The <b className="text-zinc-400">template</b> column on every
        report-feed row already exists (phase 1) and stores <code className="font-mono text-[10px]">null</code> until
        then; the report window's 🔒 template picker unlocks in the same release.
      </p>

      <div className="rounded-xl border border-zinc-800 bg-zinc-950/60 p-4">
        <div className="flex items-center gap-2.5">
          <span className="text-[16px]" aria-hidden>
            🔒
          </span>
          <div>
            <div className="text-[12.5px] font-semibold text-zinc-300">Template editor — disabled (later phase)</div>
            <div className="text-[11px] text-zinc-600">
              custom-MD shaping of the AI-summary report — planned, not built (decision 5: wired, disabled)
            </div>
          </div>
        </div>
        <div className="mt-3 min-h-[90px] w-full resize-none rounded-lg border border-dashed border-zinc-800 bg-zinc-950/40 p-3 font-mono text-[11px] leading-relaxed text-zinc-700">
          # (future) — your MD: what the summary must cover · its shape · its tone · what to drop
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            disabled
            className="cursor-not-allowed rounded-lg border border-zinc-800 px-3.5 py-1.5 text-xs font-semibold text-zinc-600 opacity-40"
          >
            Save as new revision
          </button>
          <span className="text-[11px] text-zinc-600">
            enables in a later phase — the option is already wired into the report window's template picker
          </span>
        </div>
      </div>

      {isAdmin && <p className="mt-2 text-[11px] text-zinc-600">admin tier when it lands (same as Skill rules above).</p>}
    </section>
  );
}
