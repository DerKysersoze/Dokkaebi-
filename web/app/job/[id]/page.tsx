"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { api, setToken, token, type Context, type JobDetail as JobData, type MCPSession } from "../../../lib/api";
import { Bar, CodeBadge, Md, ProviderTag, STATUS, ago, useLive } from "../../../components/ui";
import { useShell } from "../../../components/AppShell";
import { UserCluster } from "../../../components/UserCluster";
import { derivePhases, type Phase } from "../../../lib/phases";
import { Inspector } from "../../../components/job/Inspector";
import { Stepper } from "../../../components/job/Stepper";
import { CopyButton } from "../../../components/job/CopyButton";
import { DiffPanel } from "../../../components/job/DiffPanel";

function dur(a: string | null | undefined, b: string | null | undefined) {
  if (!a || !b) return "—";
  const s = Math.round((new Date(b).getTime() - new Date(a).getTime()) / 1000);
  if (s < 0) return "—";
  if (s < 60) return `${s}s`;
  return `${Math.floor(s / 60)}m ${s % 60}s`;
}

function Empty({ children }: { children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-zinc-800 px-4 py-3.5 text-xs leading-relaxed text-zinc-500">
      {children}
    </div>
  );
}

export default function JobDetail() {
  const { id } = useParams<{ id: string }>();
  const [job, setJob] = useState<JobData | null>(null);
  const [ctx, setCtx] = useState<Context | null>(null);
  const [err, setErr] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  // Human close path (orphaned / long-running jobs): mark complete | mark failed.
  const [closeNote, setCloseNote] = useState("");
  const [failReason, setFailReason] = useState("");
  const [closeBusy, setCloseBusy] = useState(false);
  const [confirming, setConfirming] = useState<"complete" | "fail" | null>(null);
  const [selected, setSelected] = useState<string | null>(null); // null → default (last phase)
  const [mcpSessions, setMcpSessions] = useState<MCPSession[]>([]); // auto connection log, display-only
  const inspRef = useRef<HTMLDivElement>(null);
  const { me } = useShell(); // header user cluster (⚙ admin + log off)

  useEffect(() => {
    api
      .sessions()
      .then((r) => setMcpSessions(r.sessions))
      .catch(() => {}); // never block the job page on the sessions panel
  }, []);

  // P2 conversation lane: mirrored turns form their own leading phase; work-shape
  // phases are derived from the non-message events only (derivePhases filters to match).
  const phases = useMemo<Phase[]>(() => {
    if (!job) return [];
    const base = derivePhases(job.events, job.status);
    const msgs = job.events.filter((e) => e.type === "message");
    if (msgs.length === 0) return base;
    const firstUser = msgs.find((m) => m.data?.role !== "assistant");
    const conv: Phase = {
      id: "conversation",
      kind: "talk",
      label: `Conversation · ${msgs.length}`,
      tone: "sky",
      seqs: msgs.map((mm) => mm.seq),
      summary: firstUser ? `What was asked — “${(firstUser.text || "").slice(0, 160)}”` : `${msgs.length} mirrored turns`,
    };
    return [conv, ...base];
  }, [job]);
  const sel = useMemo(() => {
    if (phases.length === 0) return "all";
    if (selected === "all" || phases.some((p) => p.id === selected)) return selected as string;
    return phases[phases.length - 1].id; // most recent state first
  }, [selected, phases]);

  const load = useCallback(async () => {
    if (!id) return;
    try {
      const [j, c] = await Promise.all([api.job(id), api.context(id)]);
      setJob(j);
      setCtx(c);
      setErr("");
    } catch (e: any) {
      if (e.auth) return (location.href = "/"); // board bounces to the login screen
      setErr(e.message);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);
  useLive(load, !!id);

  if (err)
    return (
      <main className="mx-auto max-w-3xl px-4 py-16">
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">{err}</div>
        <Link href="/" className="mt-4 inline-block text-sm text-zinc-400 hover:text-zinc-200">
          ← back to the board
        </Link>
      </main>
    );

  if (!job) return <main className="py-16 text-center text-sm text-zinc-500">loading…</main>;

  const st = STATUS[job.status] || STATUS.paused;
  const change = ctx?.code_change;
  const lastArtifact = [...job.events].reverse().find((e) => typeof e.data?.diff === "string");
  const artifactPhase = lastArtifact ? phases.find((p) => p.seqs.includes(lastArtifact.seq)) : null;

  function selectPhase(pid: string) {
    setSelected(pid);
    if (typeof window !== "undefined" && window.innerWidth < 1024)
      inspRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function review(action: string) {
    if (!change) return;
    setBusy(true);
    try {
      await api.review(change.id, action, comment.trim());
      setComment("");
      await load();
    } catch (e: any) {
      if (e.auth) return (location.href = "/");
      setErr(e.message);
    }
    setBusy(false);
  }

  async function closeJob(kind: "complete" | "fail") {
    if (!job) return;
    setCloseBusy(true);
    try {
      if (kind === "complete") await api.completeJob(job.id, closeNote.trim());
      else await api.failJob(job.id, failReason.trim());
      setConfirming(null);
      await load(); // board flips via the live feed; this refreshes the detail immediately
    } catch (e: any) {
      if (e.auth) return (location.href = "/");
      setErr(e.message);
    }
    setCloseBusy(false);
  }

  const jobLink = typeof window !== "undefined" ? window.location.href : "";
  const artifactDiff = lastArtifact ? (lastArtifact.data as any).diff : "";
  const artifactFile = (artifactDiff.match(/^diff --git a\/\S+ b\/(\S+)/m) || [])[1] || "";

  return (
    <main className="w-full px-4 pb-16">
      {/* ================= header ================= */}
      <header className="border-b border-zinc-800/80 py-4">
        <div className="flex items-center justify-between gap-3">
          <Link href="/" className="text-xs text-zinc-500 hover:text-zinc-300">
            ← board
          </Link>
          <div className="flex items-center gap-2">
            <span className="font-mono text-[11px] text-zinc-600">{job.id.slice(0, 8)}…{job.id.slice(-4)}</span>
            {jobLink && (
              <CopyButton
                text={jobLink}
                label="copy link"
                className="rounded-lg border border-zinc-800 bg-transparent px-2.5 py-1 text-[11px] text-zinc-400 hover:border-zinc-600 hover:text-zinc-200"
              />
            )}
            {/* ⚙ admin + log off — the same shared cluster as the board (decision 1) */}
            <span className="mx-1 h-4 w-px bg-zinc-800" aria-hidden />
            <UserCluster me={me} />
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-3">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${st.ring} ${st.text}`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${st.dot} ${job.status === "active" ? "animate-pulse" : ""}`} />
            {job.status}
          </span>
          <h1 className="max-w-4xl text-lg font-semibold leading-snug text-zinc-100">{job.task}</h1>
        </div>

        <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-zinc-500">
          <span className="flex items-center gap-1.5">
            <span className="font-medium text-zinc-300">{job.agent.name}</span>
            <ProviderTag p={job.agent.provider} m={job.agent.model} />
          </span>
          <span>
            user · <span className="text-zinc-300">{job.user}</span>
          </span>
          {job.repo && (
            <span>
              repo · <span className="text-zinc-300">{job.repo}</span>
              {job.branch ? ` @ ${job.branch}` : ""}
            </span>
          )}
          <span>{new Date(job.created_at).toLocaleString()}</span>
          <span>
            ran <span className="text-zinc-300">{dur(job.created_at, job.finished_at || job.updated_at)}</span>
          </span>
          <span>
            <span className="text-zinc-300">{(job.tokens_in || 0).toLocaleString()}</span> in /{" "}
            <span className="text-zinc-300">{(job.tokens_out || 0).toLocaleString()}</span> out
          </span>
          <span>
            <span className="text-zinc-300">${(job.cost_usd || 0).toFixed(2)}</span>
          </span>
        </div>
        <div className="mt-3 max-w-md">
          <Bar value={job.progress} active={job.status === "active" || job.status === "handoff"} />
        </div>
      </header>

      {/* ================= stepper + inspector ================= */}
      <div className="mt-5 grid grid-cols-1 items-start gap-4 lg:grid-cols-[330px_1fr]">
        <div className="space-y-3">
          <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 px-3.5 py-3.5">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
              Work phases · click to inspect
            </div>
            <Stepper
              phases={phases}
              selected={sel}
              onSelect={selectPhase}
              totalEvents={job.events.length}
            />
          </div>

          <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">Session</div>
            <div className="mt-2.5 grid gap-1.5 text-[12.5px] text-zinc-400">
              <div>
                created <span className="text-zinc-300">{new Date(job.created_at).toLocaleString()}</span>
              </div>
              <div>
                finished{" "}
                <span className="text-zinc-300">
                  {job.finished_at ? new Date(job.finished_at).toLocaleString() : "— (still running)"}
                </span>
              </div>
              <div>
                duration <span className="text-zinc-300">{dur(job.created_at, job.finished_at || job.updated_at)}</span>
              </div>
              <div>
                tokens{" "}
                <span className="text-zinc-300">
                  {(job.tokens_in || 0).toLocaleString()} in / {(job.tokens_out || 0).toLocaleString()} out
                </span>
              </div>
              <div>
                cost <span className="text-zinc-300">${(job.cost_usd || 0).toFixed(2)}</span>
              </div>
              {job.headline && (
                <div className="leading-relaxed">
                  digest <span className="text-zinc-300">“{job.headline}”</span>{" "}
                  <span className="text-zinc-600">({ctx?.job.digest_model || job.digest_model || "template"})</span>
                </div>
              )}
            </div>
            <details className="mt-3">
              <summary className="cursor-pointer select-none text-[11.5px] text-zinc-600 hover:text-zinc-400">
                export full log (JSON)
              </summary>
              <pre className="mt-1.5 max-h-70 overflow-auto rounded-lg border border-zinc-800 bg-zinc-950/80 p-2.5 font-mono text-[11px] leading-relaxed text-zinc-500">
                {JSON.stringify(job, null, 2)}
              </pre>
            </details>
          </div>
        </div>

        <div ref={inspRef} className="scroll-mt-4">
          <Inspector phases={phases} events={job.events} selected={sel} onSelect={selectPhase} task={job.task} />
        </div>
      </div>

      {/* ================= deliverables & review ================= */}
      <section>
        <div className="mb-2.5 mt-7 flex items-baseline gap-2.5">
          <h2 className="text-[15px] font-semibold text-zinc-100">Deliverables &amp; review</h2>
          <span className="text-xs text-zinc-500">independent of the selected phase</span>
        </div>
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {/* code review (formal proposal) or final change */}
          {change ? (
            <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">Code review</span>
                <CodeBadge s={change.status} />
              </div>
              <div className="mt-2 text-sm font-medium text-zinc-200">{change.title}</div>
              <div className="mt-3">
                <DiffPanel text={change.diff} />
              </div>
              {change.diff_truncated && (
                <div className="mt-1.5 text-[11px] text-amber-400/80">diff truncated in storage</div>
              )}

              {change.comments.length > 0 && (
                <div className="mt-3 space-y-2">
                  {change.comments.map((c, i) => (
                    <div key={i} className="rounded-lg border border-zinc-800 bg-zinc-950/60 px-3 py-2 text-xs">
                      <span className="text-zinc-500">
                        {c.user} · {ago(c.at)}
                      </span>
                      <div className="mt-0.5 text-zinc-300">{c.text}</div>
                    </div>
                  ))}
                </div>
              )}

              {(change.status === "ready" || change.status === "changes_requested") && (
                <div className="mt-3 space-y-2">
                  <textarea
                    value={comment}
                    onChange={(e) => setComment(e.target.value)}
                    rows={2}
                    placeholder="review comment (optional)…"
                    className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-xs outline-none focus:border-zinc-500"
                  />
                  <div className="flex gap-2">
                    <button
                      onClick={() => review("approve")}
                      disabled={busy}
                      className="rounded-lg bg-emerald-500/90 px-3 py-1.5 text-xs font-medium text-zinc-950 hover:bg-emerald-400 disabled:opacity-50"
                    >
                      approve
                    </button>
                    <button
                      onClick={() => review("request_changes")}
                      disabled={busy}
                      className="rounded-lg border border-amber-500/40 px-3 py-1.5 text-xs text-amber-300 hover:bg-amber-500/10 disabled:opacity-50"
                    >
                      request changes
                    </button>
                    <button
                      onClick={() => review("reject")}
                      disabled={busy}
                      className="rounded-lg border border-rose-500/40 px-3 py-1.5 text-xs text-rose-300 hover:bg-rose-500/10 disabled:opacity-50"
                    >
                      reject
                    </button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">Code review</div>
              {lastArtifact ? (
                <>
                  <div className="mt-3 flex flex-wrap items-center gap-2.5">
                    {artifactFile && <span className="font-mono text-xs text-zinc-300">{artifactFile}</span>}
                    <span className="text-[11px]">
                      <span className="font-semibold text-emerald-400">
                        +{(artifactDiff.match(/^\+/gm) || []).length}
                      </span>{" "}
                      <span className="font-semibold text-rose-400">
                        −{(artifactDiff.match(/^-(?!--)/gm) || []).length}
                      </span>
                    </span>
                    <span className="flex-1" />
                    <CopyButton
                      text={artifactDiff}
                      label="copy diff"
                      className="rounded-lg border border-zinc-800 bg-transparent px-2.5 py-1 text-[11px] text-zinc-400 hover:border-zinc-600 hover:text-zinc-200"
                    />
                    {artifactPhase && (
                      <button
                        onClick={() => selectPhase(artifactPhase.id)}
                        className="rounded-lg border border-zinc-800 bg-transparent px-2.5 py-1 text-[11px] text-sky-300 hover:border-sky-500/40 hover:bg-sky-500/10"
                      >
                        view in inspector →
                      </button>
                    )}
                  </div>
                  <div className="mt-3">
                    <Empty>
                      <b className="text-zinc-400">No formal code proposal</b> — the change was logged as an{" "}
                      <i>artifact</i> event (#{lastArtifact.seq}) instead of <code>code_propose</code>, so there is
                      nothing to approve here. When an agent submits a proposal, this card becomes the diff plus
                      approve · request changes · reject with your review comments.
                    </Empty>
                  </div>
                </>
              ) : (
                <div className="mt-3">
                  <Empty>
                    <b className="text-zinc-400">Nothing yet.</b> Code proposals (diffs submitted via{" "}
                    <code>code_propose</code>) appear here with approve · request changes · reject.
                  </Empty>
                </div>
              )}
            </div>
          )}

          {/* handoff / resume */}
          <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">Handoff context</span>
              {ctx && ctx.handoff_chain.length > 0 && (
                <div className="flex items-center gap-1 text-[11px] text-zinc-500">
                  {ctx.handoff_chain.map((c) => (
                    <span
                      key={c.version}
                      className="rounded border border-zinc-700 px-1.5 py-px"
                      title={`${c.created_by} · ${ago(c.at)}`}
                    >
                      v{c.version}
                    </span>
                  ))}
                </div>
              )}
            </div>
            {ctx && ctx.context_md ? (
              <>
                <div className="mt-3 max-h-96 overflow-y-auto pr-1">
                  <Md text={ctx.context_md} />
                </div>
                {ctx.diff && (
                  <details className="mt-3">
                    <summary className="cursor-pointer select-none text-xs text-zinc-400 hover:text-zinc-200">
                      diff at handoff v{ctx.snapshot_version}
                    </summary>
                    <div className="mt-2">
                      <DiffPanel text={ctx.diff} />
                    </div>
                  </details>
                )}
                <div className="mt-3 rounded-lg border border-sky-500/20 bg-sky-500/5 px-3 py-2 text-[11px] leading-5 text-sky-200/80">
                  {ctx.resume_instructions}
                </div>
              </>
            ) : (
              <div className="mt-3">
                <Empty>
                  <b className="text-zinc-400">None — completed in one pass.</b> Handed-off jobs show{" "}
                  <code>context.md</code>, the diff at that snapshot, the version chain, and resume instructions for
                  the successor agent.
                </Empty>
              </div>
            )}
          </div>

          {/* Close job — human path for orphaned / long-running jobs (POST /complete | /fail;
              same service as MCP job_complete / job_fail; irreversible — closed jobs 409) */}
          {job.status !== "completed" && job.status !== "failed" && (
            <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">Close job</span>
                <span className="text-[11px] text-zinc-600">orphaned / long-running jobs</span>
              </div>
              <div className="mt-2 text-xs leading-relaxed text-zinc-500">
                Closing is <b className="text-zinc-300">irreversible</b> — a closed job rejects further work (409) and its
                final digest is generated from the work log.
              </div>
              {confirming === null ? (
                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    onClick={() => setConfirming("complete")}
                    className="rounded-lg bg-emerald-500/90 px-3 py-1.5 text-xs font-medium text-zinc-950 hover:bg-emerald-400"
                  >
                    Mark complete
                  </button>
                  <button
                    onClick={() => setConfirming("fail")}
                    className="rounded-lg border border-rose-500/40 px-3 py-1.5 text-xs text-rose-300 hover:bg-rose-500/10"
                  >
                    Mark failed
                  </button>
                </div>
              ) : confirming === "complete" ? (
                <div className="mt-3 space-y-2">
                  <input
                    value={closeNote}
                    onChange={(e) => setCloseNote(e.target.value)}
                    placeholder="summary note (optional) — e.g. \u201corphaned — closed manually\u201d"
                    className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-xs outline-none focus:border-zinc-500"
                  />
                  <div className="flex items-center gap-2">
                    <span className="text-[11px] text-amber-300/80">final digest generated from the work log</span>
                    <span className="flex-1" />
                    <button
                      onClick={() => setConfirming(null)}
                      disabled={closeBusy}
                      className="rounded-lg border border-zinc-800 px-3 py-1.5 text-xs text-zinc-400 hover:border-zinc-600 disabled:opacity-50"
                    >
                      cancel
                    </button>
                    <button
                      onClick={() => closeJob("complete")}
                      disabled={closeBusy}
                      className="rounded-lg bg-emerald-500/90 px-3 py-1.5 text-xs font-medium text-zinc-950 hover:bg-emerald-400 disabled:opacity-50"
                    >
                      {closeBusy ? "closing…" : "confirm — mark complete"}
                    </button>
                  </div>
                </div>
              ) : (
                <div className="mt-3 space-y-2">
                  <input
                    value={failReason}
                    onChange={(e) => setFailReason(e.target.value)}
                    placeholder="reason (required) — what went wrong / why it was abandoned"
                    className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-xs outline-none focus:border-zinc-500"
                  />
                  <div className="flex items-center gap-2">
                    <span className="flex-1" />
                    <button
                      onClick={() => setConfirming(null)}
                      disabled={closeBusy}
                      className="rounded-lg border border-zinc-800 px-3 py-1.5 text-xs text-zinc-400 hover:border-zinc-600 disabled:opacity-50"
                    >
                      cancel
                    </button>
                    <button
                      onClick={() => closeJob("fail")}
                      disabled={closeBusy || !failReason.trim()}
                      className="rounded-lg border border-rose-500/40 px-3 py-1.5 text-xs text-rose-300 hover:bg-rose-500/10 disabled:opacity-50"
                    >
                      {closeBusy ? "closing…" : "confirm — mark failed"}
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </section>

      <div className="mt-7 border-t border-zinc-800/80 pt-3.5 text-[11px] leading-relaxed text-zinc-600">
        Phases are derived from the event log (type + position); structured facts are read from each event's{" "}
        <code>data</code> payload. Job {job.id} · {job.events.length} events · last update {ago(job.updated_at)}.
        {(() => {
          const s = mcpSessions.find((x) => x.first_job_id === job.id);
          if (!s) return null;
          return (
            <>
              <br />
              recorded via Dokkaebi MCP — {s.client_name || "MCP client"} {s.client_version} ({s.transport}) · {new Date(s.started_at).toLocaleString()} →{" "}
              {s.ended_at ? new Date(s.ended_at).toLocaleString() : "still connected"} · {s.tool_calls} tool calls
              {s.errors > 0 ? ` (${s.errors} errors)` : ""}
            </>
          );
        })()}
      </div>
    </main>
  );
}
