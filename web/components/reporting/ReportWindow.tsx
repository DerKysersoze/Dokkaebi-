"use client";

/**
 * ReportWindow — the "AI summary report" window (the approved mockup,
 * docs/mockups/reporting-area/index.html): scope (project · user-selected
 * timeframe · locked template) + the delegation chain (reference) + legend +
 * an async Start that NEVER blocks (decision 2: the feed goes live and the
 * summary arrives on completion).
 *
 * The timeframe is user-selected (decision 6, refined 2026-12-01): from → to
 * pickers on a 1-hour step — smallest timeframe 1 hour, max = all-time of
 * project ("all-time" quick-set: from the project's creation → now). The
 * server re-validates (400 with a readable hint) — the client checks first.
 */
import { useEffect, useState } from "react";
import type { AiSummaryRequestResult, ProjectListItem } from "../../lib/api";
import { api } from "../../lib/api";
import { Icon } from "../chrome/icons";

const H = 3600 * 1000;

function toLocalInput(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** Server timestamps are UTC but serialize WITHOUT an offset (SQLite stores
    naive UTC — FastAPI emits e.g. "2026-12-01T03:19:05"). JS parses an
    offset-less ISO as LOCAL time, which for a user west of UTC lands the
    project's creation in the FUTURE — flipping min/max and breaking the
    timeframe. Parse offset-less values as UTC (the server's contract);
    values that already carry a zone are parsed as-is. */
function serverTime(v: string | null | undefined): Date {
  const s = (v || "").trim();
  if (!s) return new Date();
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(s);
  return new Date(hasZone ? s : s.replace(" ", "T") + "Z");
}

type Props = {
  projects: ProjectListItem[];
  defaultProject: string;
  onClose: () => void;
  onStarted: (projectName: string, r: AiSummaryRequestResult) => void; // the request is live — the feed refreshes on the page
};

export function ReportWindow({ projects, defaultProject, onClose, onStarted }: Props) {
  const [proj, setProj] = useState(defaultProject || projects[0]?.name || "");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const p = projects.find((x) => x.name === proj) || projects[0];

  // Default timeframe: the last 24 h — but never before the project's
  // creation (the min bound), so a project younger than 24 h opens with a
  // valid all-time range instead of a default that violates min/max.
  useEffect(() => {
    if (!p) return;
    const floor = Math.max(serverTime(p.created_at).getTime(), Date.now() - 24 * H);
    setFrom(toLocalInput(new Date(floor)));
    setTo(toLocalInput(new Date()));
    setErr("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p?.name, p?.created_at]);

  // Esc closes (the mockup behavior)
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    addEventListener("keydown", k);
    return () => removeEventListener("keydown", k);
  }, [onClose]);

  const minLocal = p ? toLocalInput(serverTime(p.created_at)) : undefined; // all-time lower bound (UTC-correct)
  const maxLocal = toLocalInput(new Date());

  function allTime() {
    if (!p) return;
    setFrom(toLocalInput(serverTime(p.created_at)));
    setTo(toLocalInput(new Date()));
    setErr("");
  }

  async function start() {
    if (busy || !p) return;
    setErr("");
    const a = new Date(from);
    const b = new Date(to);
    if (isNaN(a.getTime()) || isNaN(b.getTime())) return setErr("pick both the from and the to time");
    if (b <= a) return setErr("the “to” time must be after the “from” time");
    if (b.getTime() - a.getTime() < H) return setErr("the timeframe must span at least 1 hour (smallest timeframe)");
    if (b.getTime() > Date.now() + 5000) return setErr("the “to” time can’t be in the future");
    setBusy(true);
    try {
      // async by design — the request is filed and the window closes at once;
      // the in-flight entry appears in the feed and flips to fed on completion
      const r = await api.aiSummary(p.name, { range_from: a.toISOString(), range_to: b.toISOString() });
      onStarted(p.name, r);
      onClose();
    } catch (e: any) {
      if (e.auth) throw e; // dead token → the page bounces to login
      setErr(e.message || String(e)); // the server's readable hint (400 span / 404 project / 422 caps)
    } finally {
      setBusy(false);
    }
  }

  function stepNode(icon: string, ghost = false) {
    return (
      <span
        className={`relative z-[2] flex h-[30px] w-[30px] flex-none items-center justify-center rounded-lg border ${
          ghost ? "border-dashed border-zinc-800 bg-transparent text-zinc-600" : "border-zinc-800 bg-zinc-950/70 text-zinc-400"
        }`}
      >
        <Icon name={icon} size={15} />
      </span>
    );
  }

  const tagNew = (
    <span className="rounded-md border border-amber-400/40 bg-amber-500/10 px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wide text-amber-300">
      new
    </span>
  );
  const tagExisting = (
    <span className="rounded-md border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wide text-emerald-300">
      already in the app
    </span>
  );

  return (
    <div
      className="fixed inset-0 z-[60] overflow-auto bg-black/62 backdrop-blur-[3px]"
      style={{ display: "flex", alignItems: "flex-start", justifyContent: "center", padding: "38px 16px" }}
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="AI summary report"
        className="w-full overflow-hidden rounded-2xl border border-zinc-800 bg-[#0c0c0f] shadow-2xl"
        style={{ maxWidth: "660px" }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* head */}
        <div className="flex items-center gap-2.5 border-b border-zinc-800/75 p-[15px]">
          <span className="flex h-[30px] w-[30px] items-center justify-center rounded-lg border border-cyan-400/40 bg-gradient-to-br from-cyan-900 to-zinc-950 text-cyan-100">
            <Icon name="sparkles" size={16} />
          </span>
          <div>
            <h3 className="text-[15px] font-bold text-zinc-100">AI summary report</h3>
            <div className="mt-px text-[11px] text-zinc-600">
              delegated to <b className="text-cyan-100">your MCP agent</b> — async · the feed updates live
            </div>
          </div>
          <button
            title="close (Esc)"
            aria-label="Close"
            onClick={onClose}
            className="ml-auto grid h-7 w-7 place-items-center rounded-lg text-zinc-600 hover:bg-zinc-900 hover:text-zinc-100"
          >
            <Icon name="x" size={14} />
          </button>
        </div>

        {/* body */}
        <div className="p-4">
          {/* scope — project · timeframe (user-selected) · template (locked) */}
          <div className="mb-4 flex flex-wrap gap-3.5">
            <div className="flex flex-col gap-1.5">
              <label className="text-[10px] font-semibold uppercase tracking-wide text-zinc-600">project</label>
              <div className="flex min-w-[150px] items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950/70 px-3 py-2 text-[12.5px] text-zinc-300">
                <select
                  value={p?.name || ""}
                  onChange={(e) => setProj(e.target.value)}
                  className="min-w-0 flex-1 cursor-pointer bg-transparent text-[12.5px] text-zinc-300 outline-none [&>option]:bg-zinc-950"
                >
                  {projects.map((x) => (
                    <option key={x.name} value={x.name}>
                      {x.name}
                    </option>
                  ))}
                </select>
                <span className="text-[10px] text-zinc-600">▾</span>
              </div>
            </div>

            <div className="flex min-w-[250px] flex-1 flex-col gap-1.5">
              <label className="text-[10px] font-semibold uppercase tracking-wide text-zinc-600">timeframe — user-selected</label>
              <div className="flex items-center gap-1.5">
                <input
                  type="datetime-local"
                  step={3600}
                  min={minLocal}
                  max={maxLocal}
                  value={from}
                  onChange={(e) => setFrom(e.target.value)}
                  className="min-w-0 flex-1 rounded-lg border border-zinc-800 bg-zinc-950/70 px-2.5 py-2 text-[12px] text-zinc-100 outline-none"
                />
                <span className="text-zinc-600">→</span>
                <input
                  type="datetime-local"
                  step={3600}
                  min={minLocal}
                  max={maxLocal}
                  value={to}
                  onChange={(e) => setTo(e.target.value)}
                  className="min-w-0 flex-1 rounded-lg border border-zinc-800 bg-zinc-950/70 px-2.5 py-2 text-[12px] text-zinc-100 outline-none"
                />
                <button
                  type="button"
                  onClick={allTime}
                  title="from the project's first activity → now"
                  className="whitespace-nowrap rounded-lg border border-zinc-800 bg-transparent px-2.5 py-2 text-[11.5px] text-zinc-400 hover:border-zinc-600 hover:text-zinc-200"
                >
                  all-time
                </button>
              </div>
              <span className="flex max-w-[230px] items-center gap-1 text-[10px] leading-relaxed text-zinc-600">
                smallest timeframe <b className="font-semibold text-amber-300">1 hour</b> · max <b className="font-semibold text-amber-300">all-time of project</b>
              </span>
            </div>

            <div className="flex flex-col gap-1.5">
              <label className="text-[10px] font-semibold uppercase tracking-wide text-zinc-600">template</label>
              <div
                title="custom MD template — coming soon (admin area · shared with skill-sets · its own MD)"
                className="flex min-w-[150px] cursor-not-allowed items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950/70 px-3 py-2 text-[12.5px] text-zinc-300 opacity-60"
              >
                <Icon name="lock" size={13} className="text-zinc-400" /> standard · dokkaebi default <span className="ml-auto text-[10px] text-zinc-600">▾</span>
              </div>
              <span className="flex max-w-[230px] items-center gap-1 text-[10px] leading-relaxed text-zinc-600">
                custom MD — <b className="font-semibold text-amber-300">coming soon</b> · admin area · shared with skill-sets · its own MD
              </span>
            </div>
          </div>

          {/* the chain — dokkaebi → your agent → back */}
          <div className="rounded-xl border border-zinc-800/75 bg-zinc-950/50 p-[15px]">
            <div className="mb-3 flex items-center gap-2 text-[10.5px] font-bold uppercase tracking-wide text-zinc-600">
              the chain <span className="h-px flex-1 bg-zinc-800/75" /> dokkaebi → your agent → back
            </div>
            <div className="flex flex-col">
              <div className="flex items-start gap-2.5 py-0.5">
                {stepNode("send")}
                <div className="min-w-0 pt-[3px]">
                  <div className="flex flex-wrap items-center gap-1.5 text-[12.5px] font-semibold text-zinc-300">
                    1 · Dokkaebi sends the request {tagNew}
                  </div>
                  <div className="mt-px text-[11px] leading-relaxed text-zinc-600">
                    posts an <code className="rounded border border-zinc-800 bg-zinc-950/70 px-1 py-px text-[10px] text-zinc-500">ai-summary</code> task to
                    your configured MCP connection — no API key lives in the worker.
                  </div>
                </div>
              </div>
              <span className="flex justify-center py-0.5"><span className="h-[13px] w-[2px] bg-zinc-800" /></span>
              <div className="flex items-start gap-2.5 py-0.5">
                {stepNode("bot")}
                <div className="min-w-0 pt-[3px]">
                  <div className="flex flex-wrap items-center gap-1.5 text-[12.5px] font-semibold text-zinc-300">
                    2 · Your MCP agent receives it {tagExisting}
                  </div>
                  <div className="mt-px text-[11px] leading-relaxed text-zinc-600">
                    the connection you already use (e.g. <code className="rounded border border-zinc-800 bg-zinc-950/70 px-1 py-px text-[10px] text-zinc-500">bionic · LM Studio</code>) — same surface, same token.
                  </div>
                </div>
              </div>
              <span className="flex justify-center py-0.5"><span className="h-[13px] w-[2px] bg-zinc-800" /></span>
              <div className="flex items-start gap-2.5 py-0.5">
                {stepNode("sparkles")}
                <div className="min-w-0 pt-[3px]">
                  <div className="flex flex-wrap items-center gap-1.5 text-[12.5px] font-semibold text-zinc-300">
                    3 · LLM summarizes the <b className="text-cyan-100">Ludicrous</b> record {tagExisting}
                  </div>
                  <div className="mt-px text-[11px] leading-relaxed text-zinc-600">
                    the project’s full structured record — every job + every event — is the input; the model condenses it.
                  </div>
                </div>
              </div>
              <span className="flex justify-center py-0.5"><span className="h-[13px] w-[2px] bg-zinc-800" /></span>
              <div className="flex items-start gap-2.5 py-0.5">
                {stepNode("clock")}
                <div className="min-w-0 pt-[3px]">
                  <div className="flex flex-wrap items-center gap-1.5 text-[12.5px] font-semibold text-zinc-300">
                    4 · Session created + logged {tagExisting}
                  </div>
                  <div className="mt-px text-[11px] leading-relaxed text-zinc-600">
                    the MD you already configured requires a job — this run is one: <code className="rounded border border-zinc-800 bg-zinc-950/70 px-1 py-px text-[10px] text-zinc-500">job·…</code>,
                    events, tokens, cost. <b className="font-semibold text-zinc-500">Scoped to the reporting surface — hidden from the work board.</b>
                  </div>
                </div>
              </div>
              <span className="flex justify-center py-0.5"><span className="h-[13px] w-[2px] bg-zinc-800" /></span>
              <div className="flex items-start gap-2.5 py-0.5">
                {stepNode("inbox")}
                <div className="min-w-0 pt-[3px]">
                  <div className="flex flex-wrap items-center gap-1.5 text-[12.5px] font-semibold text-zinc-300">
                    5 · Summary pulled from the log → fed to the dashboard {tagNew}
                  </div>
                  <div className="mt-px text-[11px] leading-relaxed text-zinc-600">
                    Dokkaebi reads the summary artifact out of the session log and feeds it into the <b className="font-semibold text-zinc-500">Report feed</b> →
                  </div>
                </div>
              </div>
              <span className="flex justify-center py-0.5"><span className="h-[13px] w-[2px] bg-zinc-800" /></span>
              {/* ghost — wired, disabled (decision 5: later, in the admin area) */}
              <div className="flex items-start gap-2.5 py-0.5">
                {stepNode("lock", true)}
                <div className="min-w-0 pt-[3px]">
                  <div className="flex flex-wrap items-center gap-1.5 text-[12.5px] font-medium text-zinc-600">
                    optional · custom MD template
                    <span className="rounded-md border border-zinc-800 bg-zinc-950/70 px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wide text-zinc-600">
                      coming soon
                    </span>
                  </div>
                  <div className="mt-px text-[11px] leading-relaxed text-zinc-600">
                    a user-authored markdown shape — lives in the <b className="font-semibold text-zinc-600">admin area, shared with the skill-sets section, as its own MD</b>.
                    The option is present but not enabled yet.
                  </div>
                </div>
              </div>
            </div>

            {/* legend */}
            <div className="mt-3.5 flex flex-wrap gap-2.5 border-t border-dashed border-zinc-800/75 pt-3 text-[10.5px] text-zinc-600">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-[3px] border border-emerald-500/40 bg-emerald-500/10" /> already in the app
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-[3px] border border-amber-400/40 bg-amber-500/10" /> new in this release
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-[3px] border border-dashed border-zinc-700 bg-transparent" /> coming soon (later release)
              </span>
            </div>
          </div>

          {/* the server's rejection hint (span < 1 h, future range, no agent, …) */}
          {err && (
            <div className="mt-3 rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-[11.5px] leading-relaxed text-rose-300">{err}</div>
          )}
        </div>

        {/* foot — async note + actions */}
        <div className="flex items-center gap-2.5 border-t border-zinc-800/75 bg-zinc-950/40 p-[13px]">
          <span className="mr-auto flex max-w-[340px] items-center gap-1.5 text-[11px] leading-relaxed text-zinc-600">
            <span className="flex h-[15px] w-[15px] flex-none items-center justify-center rounded-full border border-cyan-400/40 bg-cyan-400/10 text-cyan-100">
              <Icon name="clock" size={9} />
            </span>
            async — start it and keep working; the feed goes live and the summary arrives on completion
          </span>
          <button
            onClick={onClose}
            className="rounded-lg border border-zinc-800 bg-zinc-950/70 px-3.5 py-2 text-[12.5px] font-semibold text-zinc-300 hover:border-zinc-600 hover:bg-zinc-900 hover:text-zinc-100"
          >
            cancel
          </button>
          <button
            onClick={start}
            disabled={busy}
            className="rounded-lg border border-cyan-400/50 bg-gradient-to-b from-cyan-800 to-cyan-700 px-3.5 py-2 text-[12.5px] font-semibold text-cyan-50 shadow-[0_4px_18px_rgba(34,211,238,.18)] hover:brightness-110 disabled:cursor-default disabled:opacity-50"
          >
            {busy ? "starting…" : "Start AI summary report"}
          </button>
        </div>
      </div>
    </div>
  );
}
