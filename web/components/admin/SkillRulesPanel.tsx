import { useEffect, useState } from "react";
import { api, SkillRuleView, SkillRuleHistoryRow } from "../../lib/api";
import { SectionError, Tier, agoText, inputCls } from "./ui";

/**
 * /admin → Skill rules (docs/skill-serving-plan.md) — its own area under admin.
 *
 * The protocol MD the MCP server serves to every connecting client
 * (get_skill_md tool + dokkaebi://skill.md resource). READABLE by every
 * workspace; WRITES are admin tier and append-only — each save is a new
 * revision, the history below is the audit trail. Edits are live on the next
 * MCP call (server reads per call) — no restart, no zip, no per-machine install.
 */
export function SkillRulesPanel({
  isAdmin, rule, setRule, err, setErr,
}: {
  isAdmin: boolean;
  rule: SkillRuleView | null;
  setRule: (r: SkillRuleView) => void;
  err: Record<string, string>;
  setErr: React.Dispatch<React.SetStateAction<Record<string, string>>>;
}) {
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState<"" | "save" | "reset">("");
  const [hist, setHist] = useState<SkillRuleHistoryRow[]>([]);
  const [showHist, setShowHist] = useState(false);
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    setDraft(rule?.content ?? "");
    setDirty(false);
  }, [rule?.content]);

  const changed = rule ? draft !== rule.content : false;

  async function save() {
    if (busy || !changed) return;
    setBusy("save");
    try {
      const r = await api.putSkillRules(draft);
      setRule(r);
      setShowHist(true);
      if (showHist) setHist((await api.skillRulesHistory()).history);
      setErr((x) => {
        if (!("skill-rules" in x)) return x;
        const y = { ...x };
        delete y["skill-rules"];
        return y;
      });
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      setErrLocal(e);
    } finally {
      setBusy("");
    }
  }

  async function reset() {
    if (busy) return;
    if (!confirm("Re-adopt the repo seed file (docs/skill/dokkaebi-skill.md) as a new revision? Unsaved edits here are discarded. History is kept.")) return;
    setBusy("reset");
    try {
      const r = await api.resetSkillRules();
      setRule(r);
      if (showHist) setHist((await api.skillRulesHistory()).history);
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      setErrLocal(e);
    } finally {
      setBusy("");
    }
  }

  function setErrLocal(e: any) {
    setErr((x) => ({ ...x, "skill-rules": e.message || String(e) }));
  }

  async function toggleHist() {
    if (showHist) {
      setShowHist(false);
      return;
    }
    setShowHist(true);
    if (hist.length === 0) {
      try {
        setHist((await api.skillRulesHistory()).history);
      } catch (e: any) {
        if (e.auth) { location.href = "/"; return; }
        setErrLocal(e);
      }
    }
  }

  return (
    <section id="skill-rules" className="mb-7 scroll-mt-20">
      <div className="mb-1 flex items-center gap-2.5">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Skill rules</span>
        <Tier kind="admin" />
      </div>
      <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">
        The protocol MD every connecting client follows — served by the server itself
      </h2>

      <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11.5px] text-zinc-400">
        {rule ? (
          <>
            <span>
              version <b className="font-mono text-zinc-200">{rule.version || "unlabelled"}</b>
            </span>
            <span>
              revision <b className="font-mono text-zinc-200">#{rule.revision || "seed"}</b>
            </span>
            <span>
              {rule.updated ? `${agoText(rule.updated)} by ${rule.updated_by}` : "never saved (seed)"}
            </span>
            <span>
              <b className="font-mono text-zinc-200">{rule.size.toLocaleString()}</b> chars
            </span>
            <span
              title={
                rule.source === "db"
                  ? "an admin revision is the source of truth — the repo file is the seed/reset source only"
                  : "no revision saved yet — the repo seed file is being served (docs/skill/dokkaebi-skill.md)"
              }
            >
              source{" "}
              <b className={rule.source === "db" ? "text-emerald-300" : "text-amber-300"}>
                {rule.source === "db" ? "database" : "seed file"}
              </b>
            </span>
          </>
        ) : (
          <span className="text-zinc-500">loading…</span>
        )}
      </div>

      <p className="mb-3 rounded-lg border border-dashed border-zinc-800 px-3 py-2 text-[11.5px] leading-relaxed text-zinc-500">
        Served to clients at connect time (short bootstrap <code className="font-mono text-[10px]">instructions</code>) and on demand —{" "}
        <code className="font-mono text-[10px]">get_skill_md()</code> tool, <code className="font-mono text-[10px]">dokkaebi://skill.md</code> +{" "}
        <code className="font-mono text-[10px]">dokkaebi://skill/version</code> resources. Saving here is LIVE on the next MCP call — no restart, no zip, no
        per-machine skill install. Non-admins: read-only (403 on write).
      </p>

      <textarea
        value={draft}
        onChange={(e) => {
          setDraft(e.target.value);
          setDirty(true);
        }}
        spellCheck={false}
        aria-label="Protocol MD"
        className={`min-h-[380px] w-full resize-y rounded-xl border border-zinc-800 bg-zinc-950/80 p-3 font-mono text-[11.5px] leading-relaxed text-zinc-300 outline-none focus:border-zinc-500 ${
          !isAdmin ? "opacity-80" : ""
        }`}
      />

      <div className="mt-3 flex flex-wrap items-center gap-2.5">
        <button
          onClick={save}
          disabled={!isAdmin || busy !== "" || !changed}
          className="rounded-lg border border-zinc-700 bg-zinc-800/70 px-3.5 py-1.5 text-xs font-semibold text-zinc-200 hover:bg-zinc-700 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {busy === "save" ? "saving…" : "Save as new revision"}
        </button>
        <button
          onClick={reset}
          disabled={!isAdmin || busy !== ""}
          className="rounded-lg border border-zinc-800 px-3 py-1.5 text-xs text-zinc-400 hover:bg-zinc-800/60 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {busy === "reset" ? "resetting…" : "Reset to seed file"}
        </button>
        <button
          onClick={toggleHist}
          disabled={!isAdmin}
          className="rounded-lg border border-zinc-800 px-3 py-1.5 text-xs text-zinc-400 hover:bg-zinc-800/60 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {showHist ? "Hide history" : "History"}
        </button>
        {!isAdmin && <span className="text-[11px] text-zinc-500">writes need the admin role (users.is_admin)</span>}
      </div>

      {showHist && (
        <div className="mt-3 overflow-hidden rounded-xl border border-zinc-800">
          {hist.length === 0 && <p className="px-3 py-2.5 text-[11px] text-zinc-500">no revisions saved yet — the seed file is being served</p>}
          {hist.map((h) => (
            <div key={h.revision} className="flex flex-wrap items-center gap-x-4 gap-y-0.5 border-b border-zinc-800/70 px-3 py-2 text-[11.5px] last:border-b-0">
              <span className="font-mono text-zinc-300">#{h.revision}</span>
              <span className="text-zinc-500">{h.version || "unlabelled"}</span>
              <span className="rounded border border-zinc-700 px-1.5 py-px text-[9.5px] font-bold uppercase tracking-wider text-zinc-400">{h.action}</span>
              <span className="text-zinc-500">{h.updated_by}</span>
              <span className="text-zinc-600">{h.size.toLocaleString()} chars</span>
              <span className="ml-auto text-zinc-600">{h.updated ? agoText(h.updated) : ""}</span>
            </div>
          ))}
        </div>
      )}

      <SectionError msg={err["skill-rules"]} />
    </section>
  );
}
