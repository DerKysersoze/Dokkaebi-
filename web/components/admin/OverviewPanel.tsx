import type { Overview } from "../../lib/api";

export function OverviewPanel({ overview }: { overview: Overview | null }) {
  return (
    <section id="status" className="mb-9 scroll-mt-20">
      <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Status · read only</span>
      <h2 className="mt-1.5 mb-4 text-[15px] font-semibold text-zinc-100">The observatory watching itself</h2>
      {overview && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-3.5">
            <div className="flex items-center justify-between">
              <b className="text-[13.5px] text-zinc-100">Gateway</b>
              <span className="rounded-full border border-emerald-400/40 bg-emerald-400/10 px-2 py-px text-[10.5px] font-semibold text-emerald-300">
                ok · v{overview.api_version}
              </span>
            </div>
            <p className="mt-1.5 text-[11.5px] text-zinc-500">
              REST + WebSocket · {overview.live_ws_clients} live socket client{overview.live_ws_clients === 1 ? "" : "s"} on the board feed
            </p>
          </div>
          <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-3.5">
            <div className="flex items-center justify-between">
              <b className="text-[13.5px] text-zinc-100">Worker</b>
              <span
                className={`rounded-full border px-2 py-px text-[10.5px] font-semibold ${
                  overview.worker_queue.failed > 0
                    ? "border-rose-400/40 bg-rose-400/10 text-rose-300"
                    : "border-zinc-700 bg-zinc-900 text-zinc-400"
                }`}
              >
                queue {overview.worker_queue.pending} pending · {overview.worker_queue.failed} failed
              </span>
            </div>
            <p className="mt-1.5 text-[11.5px] text-zinc-500">digests + reaper — chain & idle thresholds set under Models / Session behavior below</p>
          </div>
          <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-3.5">
            <div className="flex items-center justify-between">
              <b className="text-[13.5px] text-zinc-100">Store</b>
              <span className="rounded border border-zinc-700 bg-zinc-950 px-1.5 py-px text-[10.5px] text-zinc-400">{overview.db_backend}</span>
            </div>
            <p className="mt-1.5 text-[11.5px] text-zinc-500">append-only events + versioned snapshots · {overview.counts.users_total} workspace{overview.counts.users_total === 1 ? "" : "s"} on this deployment</p>
          </div>
          <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-3.5">
            <div className="flex items-center justify-between">
              <b className="text-[13.5px] text-zinc-100">Your rollup</b>
              <span className="rounded border border-zinc-700 bg-zinc-950 px-1.5 py-px text-[10.5px] text-zinc-400">
                {overview.counts.agents} agents · {overview.counts.jobs} jobs
              </span>
            </div>
            <p className="mt-1.5 text-[11.5px] text-zinc-500">{overview.counts.sessions_visible} recorded MCP session(s) — full log in Connections below</p>
          </div>
        </div>
      )}
    </section>
  );
}
