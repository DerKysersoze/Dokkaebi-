"use client";

/**
 * SwarmCard — the project detail window (docs/project-swarm.md §4.3).
 *
 * Phase 4: the shell (header · pips · goal read-only · work types read-only).
 * Phase 5 (this build): goal editing + change history, work-type editing,
 * the time-frame lens (1h | 1d | 1w | 1q, default 1w), and the job list with
 * amber "outside filter" mismatch flags. Row click → the canvas JobPopup
 * (which already has the move-out select).
 * Phase 6: the 4-level reports + archive (placeholder below until then).
 *
 * Data: the full project row is fetched here (goal_history, …) and kept
 * fresh after every PATCH; `jobs` (the circle's live jobs) comes from the
 * canvas, so live socket refreshes flow straight into the list.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { api, Job, Member, Project, ProjectLevel, ProjectSummary, ProjectSummaryMeta, ProjectWindow } from "../../lib/api";
import { WORKFLOW_META, TONE_COLOR } from "../../lib/workflows";
import { ago, Md, STATUS } from "../ui";
import { Icon } from "../chrome/icons";

const LENS_MS: Record<ProjectWindow, number> = {
  "1h": 3_600_000,
  "1d": 86_400_000,
  "1w": 604_800_000,
  "1q": 7_776_000_000, // 90 days, same rule as the server
};
const LENS_LABEL: Record<ProjectWindow, string> = {
  "1h": "the last hour",
  "1d": "the last day",
  "1w": "the last week",
  "1q": "the last quarter",
};
const LENSES: ProjectWindow[] = ["1h", "1d", "1w", "1q"];
// Levels offered (2026-11-27, approved): detailed + ludicrous only — short/medium
// dropped as redundant. Full ProjectLevel type kept for archived older reports.
const LEVELS: ProjectLevel[] = ["detailed", "ludicrous"];
// which engine produced the report (accountability — shown on every report)
const MODEL_BADGE: Record<string, string> = {
  template: "border-amber-500/40 bg-amber-500/10 text-amber-300",
  structured: "border-cyan-400/40 bg-cyan-400/10 text-cyan-300",
};
const modelCls = (m: string) => MODEL_BADGE[m] || "border-emerald-500/40 bg-emerald-500/10 text-emerald-300";

/** Up to 3 initial-bubbles + a `+N` bubble (docs/project-swarm.md §4.1).
 *  Shared by the circle label and this header, so one implementation. */
export function Pips({ members, size = "sm" }: { members: Member[]; size?: "sm" | "md" }) {
  if (members.length === 0) return null;
  const shown = members.slice(0, 3);
  const extra = members.length - shown.length;
  const tip = `shared with ${members
    .map((m) => m.username + (m.role === "owner" ? " (owner)" : ""))
    .join(", ")}`;
  const cls =
    size === "md"
      ? "h-[22px] w-[22px] text-[10px]"
      : "h-[18px] w-[18px] text-[9px]";
  return (
    <span className="flex items-center justify-end" title={tip}>
      <span className="flex -space-x-1">
        {shown.map((m) => (
          <span
            key={m.username}
            title={`${m.username} · ${m.role}`}
            className={`grid ${cls} place-items-center rounded-full border bg-zinc-900 font-bold uppercase text-zinc-200`}
            style={{
              borderColor: m.role === "owner" ? "rgba(34,211,238,.85)" : "rgba(82,82,91,.9)",
              boxShadow: m.role === "owner" ? "0 0 6px rgba(34,211,238,.35)" : "none",
            }}
          >
            {m.username.slice(0, 1)}
          </span>
        ))}
        {extra > 0 && (
          <span
            className={`grid ${cls} place-items-center rounded-full border border-zinc-600 bg-zinc-900 font-semibold text-zinc-300`}
            title={`+${extra} more`}
          >
            +{extra}
          </span>
        )}
      </span>
    </span>
  );
}

export function SwarmCard({
  name,
  jobs,
  onClose,
  onOpenJob,
  onToast,
}: {
  name: string;
  jobs: Job[];
  onClose: () => void;
  onOpenJob: (id: string) => void;
  onToast: (m: string) => void;
}) {
  const [p, setP] = useState<Project | null>(null);
  const [err, setErr] = useState("");
  const [lens, setLens] = useState<ProjectWindow>("1w");

  // goal editing
  const [editingGoal, setEditingGoal] = useState(false);
  const [goalDraft, setGoalDraft] = useState("");
  const [showHistory, setShowHistory] = useState(false);

  // work-type editing
  const [editingTypes, setEditingTypes] = useState(false);
  const [allowDraft, setAllowDraft] = useState<string[] | null>(null);

  const [busy, setBusy] = useState(false);

  // reports (Phase 6) — generated on demand from the lens; the archive is
  // append-only (there is no delete endpoint — accountability)
  const [level, setLevel] = useState<ProjectLevel>("detailed"); // default: stakeholder level (short/medium no longer offered)
  const [genBusy, setGenBusy] = useState(false);
  const [repErr, setRepErr] = useState("");
  const [report, setReport] = useState<ProjectSummary | null>(null);
  const [archive, setArchive] = useState<ProjectSummaryMeta[] | null>(null); // null = loading
  const reportRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let live = true;
    api
      .projectDetail(name)
      .then((d) => live && setP(d))
      .catch((e) => live && setErr(e.message || String(e)));
    return () => {
      live = false;
    };
  }, [name]);

  useEffect(() => {
    let live = true;
    api
      .summaries(name, 20)
      .then((d) => live && setArchive(d.summaries))
      .catch(() => live && setArchive([]));
    return () => {
      live = false;
    };
  }, [name]);

  // the lens scopes the job list (client-side, on updated_at) and will be the
  // default window for report generation in Phase 6
  const inLens = useMemo(() => {
    const cutoff = Date.now() - LENS_MS[lens];
    return jobs
      .filter((j) => new Date(j.updated_at).getTime() >= cutoff)
      .sort((a, b) => (b.updated_at || "").localeCompare(a.updated_at || ""));
  }, [jobs, lens]);

  const allow = p?.work_type_allow ?? null;
  const isOutside = (j: Job) => allow !== null && !allow.includes(j.work_type || "");
  const active = jobs.filter((j) => j.status === "active" || j.status === "handoff").length;

  function startGoalEdit() {
    setGoalDraft(p?.goal || "");
    setEditingGoal(true);
  }
  async function saveGoal() {
    if (busy) return;
    setBusy(true);
    try {
      const next = await api.patchProject(name, { goal: goalDraft.trim() });
      setP(next);
      setEditingGoal(false);
      onToast(goalDraft.trim() ? "goal updated — logged with who + when" : "goal cleared — the clear is logged in history");
    } catch (e: any) {
      onToast(e.message || "save failed");
    } finally {
      setBusy(false);
    }
  }
  function startTypeEdit() {
    setAllowDraft(p?.work_type_allow ? [...p.work_type_allow] : null);
    setEditingTypes(true);
  }
  async function saveTypes() {
    if (busy) return;
    setBusy(true);
    try {
      const next = await api.patchProject(name, { work_type_allow: allowDraft });
      setP(next);
      setEditingTypes(false);
      onToast(allowDraft ? `work types: ${allowDraft.join(", ")} — others flagged, never blocked` : "work types: all accepted");
    } catch (e: any) {
      onToast(e.message || "save failed");
    } finally {
      setBusy(false);
    }
  }

  // ── reports (Phase 6) ─────────────────────────────────────────────
  function scrollToReport() {
    window.setTimeout(() => reportRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 60);
  }
  async function generateReport() {
    if (genBusy) return;
    setGenBusy(true);
    setRepErr("");
    try {
      // the lens above IS the report window — one mental model
      const s = await api.summarize(name, level, lens);
      setReport(s);
      setArchive((a) => [s, ...(a || []).filter((x) => x.id !== s.id)]);
      onToast(`report archived — ${level} · ${lens} · ${s.model}`);
      scrollToReport();
    } catch (e: any) {
      setRepErr(e.message || "generation failed");
    } finally {
      setGenBusy(false);
    }
  }
  async function viewReport(id: string) {
    if (report?.id === id) {
      scrollToReport();
      return;
    }
    setRepErr("");
    try {
      setReport(await api.summaryGet(name, id));
      scrollToReport();
    } catch (e: any) {
      setRepErr(e.message || "could not load that archived report");
    }
  }

  const btn =
    "rounded-md border border-zinc-800 px-2 py-0.5 text-[10.5px] text-zinc-400 hover:border-zinc-600 hover:text-zinc-200 disabled:opacity-40";
  const btnPrimary =
    "rounded-lg bg-zinc-100 px-3 py-1 text-[11.5px] font-medium text-zinc-950 hover:bg-white disabled:opacity-40";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-[2px]" onClick={onClose}>
      <div
        className="max-h-[85vh] w-full max-w-[860px] overflow-y-auto rounded-xl border border-zinc-700 bg-zinc-950 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* ── header ─────────────────────────────────────────────── */}
        <div className="flex items-center gap-2.5 border-b border-zinc-800 px-5 py-3.5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="truncate text-[16px] font-semibold text-zinc-100">{name}</h2>
              {p && p.members.length > 1 && (
                <span className="rounded border border-cyan-400/40 bg-cyan-400/10 px-1.5 py-px text-[10px] font-medium tracking-wide text-cyan-300">
                  ⇄ shared
                </span>
              )}
            </div>
            <div className="mt-0.5 text-[11px] text-zinc-500">
              {jobs.length} job{jobs.length === 1 ? "" : "s"}
              {active > 0 ? ` · ${active} active` : ""}
            </div>
          </div>
          <span className="ml-auto flex items-center gap-3">
            <Pips members={p?.members || []} size="md" />
            <button onClick={onClose} title="close (Esc)" aria-label="Close" className="rounded-md px-2 py-0.5 text-zinc-500 hover:bg-zinc-900 hover:text-zinc-200">
              <Icon name="x" size={13} />
            </button>
          </span>
        </div>

        <div className="space-y-5 px-5 py-4">
          {/* ── goal (endstate) — human-only, logged ─────────────── */}
          <section>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500">
                goal · endstate
              </h3>
              {p?.goal && (
                <span
                  className="flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-px text-[10px] font-medium text-emerald-300"
                  title="only a human can set or change the goal"
                >
                  <Icon name="shield" size={11} /> human-approved
                </span>
              )}
              <span className="ml-auto flex items-center gap-1.5">
                {p && p.goal_history.length > 0 && !editingGoal && (
                  <button className={btn} onClick={() => setShowHistory((v) => !v)}>
                    {showHistory ? "hide history" : `history (${p.goal_history.length})`}
                  </button>
                )}
                {!editingGoal && (
                  <button className={btn} onClick={startGoalEdit}>
                    {p?.goal ? "edit goal" : "set goal"}
                  </button>
                )}
              </span>
            </div>

            {p?.goal && !editingGoal && (
              <div className="mt-2 rounded-lg border border-zinc-800 bg-zinc-900/50 px-3.5 py-2.5 text-[13px] leading-relaxed text-zinc-200">
                {p.goal}
                {p.goal_set_by && (
                  <div className="mt-1.5 text-[10.5px] text-zinc-500">
                    set by <b className="text-zinc-300">{p.goal_set_by}</b>
                    {p.goal_set_at ? ` · ${ago(p.goal_set_at)}` : ""}
                  </div>
                )}
              </div>
            )}

            {(!p?.goal || editingGoal) && (
              <div className="mt-2 space-y-2">
                {!p?.goal && <div className="text-[12px] text-zinc-500">no goal set — set one below</div>}
                <textarea
                  value={goalDraft}
                  onChange={(e) => setGoalDraft(e.target.value)}
                  rows={2}
                  placeholder="what must be delivered for this project to count as done?"
                  maxLength={4000}
                  className="w-full resize-y rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-[13px] leading-relaxed text-zinc-200 outline-none placeholder:text-zinc-600 focus:border-zinc-500"
                />
                <div className="flex items-center gap-2">
                  <button className={btnPrimary} onClick={saveGoal} disabled={busy}>
                    {busy ? "saving…" : p?.goal ? "save goal" : "set goal"}
                  </button>
                  {p?.goal && (
                    <button className={btn} onClick={() => setEditingGoal(false)} disabled={busy}>
                      cancel
                    </button>
                  )}
                  <span className="text-[10px] text-zinc-600">
                    save empty to clear — clears are logged in the history. human-set; agents can never change it.
                  </span>
                </div>
              </div>
            )}

            {showHistory && p && p.goal_history.length > 0 && (
              <div className="mt-2 space-y-1 rounded-lg border border-zinc-800/70 bg-zinc-950/60 px-3.5 py-2.5">
                {[...p.goal_history].reverse().map((h, i) => (
                  <div key={i} className="flex items-baseline gap-2 text-[11.5px]">
                    <span className={`shrink-0 ${h.text ? "text-zinc-300" : "text-zinc-500 italic"}`}>
                      {h.text ? `“${h.text.length > 90 ? h.text.slice(0, 90) + "…" : h.text}”` : "cleared the goal"}
                    </span>
                    <span className="ml-auto shrink-0 text-[10px] text-zinc-600">
                      {h.set_by} · {ago(h.set_at)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* ── acceptable work types — soft filter ──────────────── */}
          <section>
            <div className="flex items-center gap-2">
              <h3 className="text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500">
                acceptable work types
              </h3>
              {!editingTypes && (
                <span className="text-[10px] text-zinc-600">
                  {allow === null ? "everything is accepted" : "other types are accepted but flagged"}
                </span>
              )}
              <span className="ml-auto">
                {!editingTypes && (
                  <button className={btn} onClick={startTypeEdit}>
                    edit types
                  </button>
                )}
              </span>
            </div>

            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {editingTypes ? (
                <>
                  <TypeChip
                    label="All"
                    active={allowDraft === null}
                    onClick={() => setAllowDraft(null)}
                  />
                  {Object.keys(WORKFLOW_META).map((k) => {
                    const m = WORKFLOW_META[k];
                    const active = allowDraft !== null && allowDraft.includes(k);
                    return (
                      <TypeChip
                        key={k}
                        icon={m.icon}
                        label={m.label}
                        active={active}
                        onClick={() => {
                          if (allowDraft === null) setAllowDraft([k]);
                          else if (allowDraft.includes(k)) {
                            const next = allowDraft.filter((x) => x !== k);
                            setAllowDraft(next.length ? next : null);
                          } else setAllowDraft([...allowDraft, k]);
                        }}
                      />
                    );
                  })}
                  <span className="ml-2 flex items-center gap-1.5">
                    <button className={btnPrimary} onClick={saveTypes} disabled={busy}>
                      {busy ? "saving…" : "save"}
                    </button>
                    <button className={btn} onClick={() => setEditingTypes(false)} disabled={busy}>
                      cancel
                    </button>
                  </span>
                </>
              ) : allow === null ? (
                <span className="rounded-md border border-zinc-700 bg-zinc-900/70 px-2 py-0.5 text-[11px] text-zinc-300">
                  all work types
                </span>
              ) : (
                allow.map((k) => {
                  const m = WORKFLOW_META[k] || WORKFLOW_META.custom;
                  return (
                    <span
                      key={k}
                      className="rounded-md border px-2 py-0.5 text-[11px]"
                      style={{
                        color: TONE_COLOR[m.tone] || "#a1a1aa",
                        borderColor: `${TONE_COLOR[m.tone] || "#a1a1aa"}55`,
                        background: `${TONE_COLOR[m.tone] || "#a1a1aa"}12`,
                      }}
                    >
                      {m.icon} {m.label}
                    </span>
                  );
                })
              )}
            </div>
          </section>

          {/* ── work log (within the time-frame lens) ────────────── */}
          <section>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500">
                work in this project
              </h3>
              <span className="text-[10px] text-zinc-600">
                {inLens.length} of {jobs.length} jobs · {LENS_LABEL[lens]}
              </span>
              <span className="ml-auto flex overflow-hidden rounded-md border border-zinc-800">
                {LENSES.map((l) => (
                  <button
                    key={l}
                    onClick={() => setLens(l)}
                    className={`px-2.5 py-0.5 text-[10.5px] font-medium transition-colors ${
                      lens === l ? "bg-cyan-400/15 text-cyan-200" : "text-zinc-500 hover:bg-zinc-900 hover:text-zinc-300"
                    }`}
                  >
                    {l}
                  </button>
                ))}
              </span>
            </div>

            <div className="mt-2 space-y-1">
              {inLens.map((j) => {
                const st = STATUS[j.status] || STATUS.paused;
                const m = WORKFLOW_META[j.work_type || "custom"] || WORKFLOW_META.custom;
                const outside = isOutside(j);
                return (
                  <button
                    key={j.id}
                    data-job-row={j.id}
                    onClick={() => onOpenJob(j.id)}
                    title={`${j.task} — click for details`}
                    className="flex w-full items-center gap-2.5 rounded-lg border border-zinc-800/80 bg-zinc-900/40 px-3 py-2 text-left hover:border-zinc-600 hover:bg-zinc-900"
                  >
                    <span className="w-4 shrink-0 text-center text-[12px]" style={{ color: TONE_COLOR[m.tone] || "#a1a1aa" }}>
                      {m.icon}
                    </span>
                    <span className="min-w-0 flex-1 truncate text-[12.5px] text-zinc-200">{j.task}</span>
                    {outside && (
                      <span
                        className="shrink-0 rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-px text-[9.5px] font-medium text-amber-300"
                        title={`work type “${m.label}” is not in this project's acceptable list — flagged, never blocked`}
                      >
                        ⚠ outside filter
                      </span>
                    )}
                    <span className={`flex shrink-0 items-center gap-1 text-[10.5px] ${st.text}`}>
                      <span className={`h-1.5 w-1.5 rounded-full ${st.dot} ${j.status === "active" ? "animate-pulse" : ""}`} />
                      {j.status}
                    </span>
                    <span className="shrink-0 text-[10.5px] text-zinc-600">
                      {ago(j.updated_at)} · {j.agent.name} · ${j.cost_usd.toFixed(2)}
                    </span>
                  </button>
                );
              })}
              {inLens.length === 0 && (
                <div className="rounded-lg border border-dashed border-zinc-800 px-3.5 py-3 text-[11.5px] text-zinc-600">
                  {jobs.length === 0
                    ? "no work here yet — drag cards in"
                    : `no work ${LENS_LABEL[lens]} — widen the lens, or drag cards in`}
                </div>
              )}
            </div>
          </section>

          {/* ── summary reports (Phase 6) — on demand, archived forever ── */}
          <section className="rounded-lg border border-zinc-800/80">
            <div className="flex flex-wrap items-center gap-2 px-3.5 pt-3">
              <h3 className="text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500">
                summary reports
              </h3>
              <span className="text-[10px] text-zinc-600">
                window = the lens above · generated on demand · archived forever
              </span>
              <span className="ml-auto flex flex-wrap items-center gap-2">
                <span className="flex overflow-hidden rounded-md border border-zinc-800">
                  {LEVELS.map((l) => (
                    <button
                      key={l}
                      onClick={() => setLevel(l)}
                      className={`px-2.5 py-0.5 text-[10.5px] font-medium transition-colors ${
                        level === l ? "bg-cyan-400/15 text-cyan-200" : "text-zinc-500 hover:bg-zinc-900 hover:text-zinc-300"
                      }`}
                    >
                      {l}
                    </button>
                  ))}
                </span>
                <button className={btnPrimary} onClick={generateReport} disabled={genBusy}>
                  {genBusy ? "generating…" : "generate report"}
                </button>
              </span>
            </div>

            <div className="px-3.5 pb-3.5 pt-2.5">
              {repErr && (
                <div className="mb-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-[12px] text-rose-300">
                  {repErr}
                </div>
              )}

              {report ? (
                <div ref={reportRef} className="rounded-lg border border-zinc-800 bg-zinc-900/40">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-zinc-800/70 px-3.5 py-2 text-[10.5px] text-zinc-500">
                    <b className="text-[11px] text-zinc-200">{report.level}</b>
                    <span>· window {report.window}</span>
                    <span className={`rounded border px-1.5 py-px text-[9.5px] font-medium ${modelCls(report.model)}`}>
                      {report.model}
                    </span>
                    <span>
                      · {report.job_count} jobs in scope · {report.event_count} events
                    </span>
                    <span className="ml-auto">
                      by <b className="text-zinc-300">{report.created_by}</b> · {ago(report.created_at)}
                    </span>
                  </div>
                  <div className="max-h-[380px] overflow-y-auto px-3.5 py-3">
                    <Md text={report.markdown} />
                  </div>
                </div>
              ) : (
                <div className="rounded-lg border border-dashed border-zinc-800 px-3.5 py-3 text-[11.5px] leading-relaxed text-zinc-600">
                  {genBusy ? (
                    <>
                      generating <b className="text-zinc-400">{level}</b> for <b className="text-zinc-400">{lens}</b> …{" "}
                      LLM reports can take up to ~30 s — if no LLM is reachable a deterministic template report
                      is produced instead, and everything is still archived.
                    </>
                  ) : (
                    <>
                      no report open — pick a level and <b className="text-zinc-400">generate</b> one from the lens
                      above, or open a past report below.
                    </>
                  )}
                </div>
              )}

              {/* the archive — append-only by design (no delete endpoint exists) */}
              <div className="mt-3">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">
                  past reports {archive ? `(${archive.length})` : "…"}{" "}
                  <span className="font-normal normal-case tracking-normal">
                    — append-only · nothing can be deleted
                  </span>
                </div>
                {archive === null ? (
                  <div className="mt-1.5 text-[11px] text-zinc-600">loading archive…</div>
                ) : archive.length === 0 ? (
                  <div className="mt-1.5 text-[11px] text-zinc-600">
                    no reports yet — the first one you generate will appear here.
                  </div>
                ) : (
                  <div className="mt-1.5 space-y-1">
                    {archive.map((s) => {
                      const sel = report?.id === s.id;
                      return (
                        <button
                          key={s.id}
                          onClick={() => viewReport(s.id)}
                          className={`flex w-full flex-wrap items-center gap-x-2 gap-y-0.5 rounded-lg border px-3 py-1.5 text-left text-[11px] transition-colors ${
                            sel
                              ? "border-cyan-400/40 bg-cyan-400/5"
                              : "border-zinc-800/70 bg-zinc-900/30 hover:border-zinc-600"
                          }`}
                        >
                          <b className={sel ? "text-cyan-200" : "text-zinc-300"}>{s.level}</b>
                          <span className="text-zinc-500">{s.window}</span>
                          <span className={`rounded border px-1.5 py-px text-[9.5px] font-medium ${modelCls(s.model)}`}>
                            {s.model}
                          </span>
                          <span className="text-zinc-500">
                            {s.job_count} jobs · {s.event_count} events
                          </span>
                          <span className="ml-auto text-zinc-600">
                            {s.created_by} · {ago(s.created_at)}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          </section>

          {err && <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-[12px] text-rose-300">{err}</div>}
        </div>
      </div>
    </div>
  );
}

function TypeChip({
  icon,
  label,
  active,
  onClick,
}: {
  icon?: string;
  label: string;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`rounded-md border px-2 py-0.5 text-[11px] transition-colors ${
        active
          ? "border-cyan-400/60 bg-cyan-400/10 text-cyan-200"
          : "border-zinc-800 bg-zinc-950 text-zinc-400 hover:border-zinc-600 hover:text-zinc-200"
      }`}
    >
      {icon ? `${icon} ` : ""}
      {label}
    </button>
  );
}
