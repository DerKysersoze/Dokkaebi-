import { useState } from "react";
import type { SettingRow } from "../../lib/api";
import { ChainEditor, NumField, SectionError, SetRow, SourceChip, Tier, Toggle } from "./ui";
import { Icon } from "../chrome/icons";
import { ProviderKeysPanel } from "./ProviderKeysPanel";

const DEFAULT_POLICY = { min_length: 8, require_upper: false, require_digit: false, require_symbol: false };

export function DeploymentSettingsPanel({
  admBy, isAdmin, putAdmin, setAdmRows, err,
}: {
  admBy: Record<string, SettingRow>;
  isAdmin: boolean;
  putAdmin: (key: string, value: boolean | number | string | Record<string, boolean | number> | null, revert?: () => void) => Promise<void>;
  setAdmRows: React.Dispatch<React.SetStateAction<SettingRow[]>>;
  err: Record<string, string>;
}) {
  // password_policy (docs/auth-redesign-plan.md §5.4) — the one object-valued
  // row. The validator accepts partial objects (omitted keys → defaults), but
  // we always commit the FULL object so the UI is the single source of truth.
  const policy = (admBy.password_policy?.value ?? DEFAULT_POLICY) as Record<string, boolean | number>;
  const commitPolicy = (patch: Record<string, boolean | number>) => {
    const next = { ...policy, ...patch };
    putAdmin("password_policy", next, () =>
      setAdmRows((r) => r.map((x) => (x.key === "password_policy" ? { ...x, value: policy } : x))),
    );
  };

  // Provider-key credential status (docs/models-keys-plan.md D5) — lifted from
  // ProviderKeysPanel so the digest-chain editor can show per-hop dots.
  const [cred, setCred] = useState<Record<string, boolean>>({});

  return (
    <>
      {!isAdmin && (
        <div className="mb-6 flex gap-2.5 rounded-lg border border-violet-400/35 bg-violet-400/[0.07] px-3 py-2.5 text-[12px] leading-relaxed text-violet-200">
          <Icon name="shield" size={15} className="text-violet-300" />
          <div>
            <b className="text-violet-100">Admin level.</b> Everything below writes <i>deployment-wide</i>, for every workspace. Without the admin role these rows are disabled — values stay readable, saves are blocked with 403 ({" "}
            <code className="font-mono text-[11px]">users.is_admin</code>; promote via <code className="font-mono text-[11px]">scripts/seed.py &lt;user&gt; --admin</code>).
          </div>
        </div>
      )}

      <section id="access" className="mb-7 scroll-mt-20">
        <div className="mb-1 flex items-center gap-2.5">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Access & signup</span>
          <Tier kind="admin" />
        </div>
        <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">Who can create a workspace at all — and what their password must look like</h2>
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 py-1">
          <SetRow title="Open signup" desc="Anyone can create a workspace + token (test mode). Off ⇒ login-only once real auth lands." disabled={!isAdmin}>
            <Toggle on={!!admBy.allow_open_signup?.value} onChange={(v) => putAdmin("allow_open_signup", v)} disabled={!isAdmin} />
            {admBy.allow_open_signup && <SourceChip row={admBy.allow_open_signup} />}
          </SetRow>
          <SetRow
            title="Password policy"
            desc="Enforced when a password is set, changed, or reset. Default: min 8 characters, no character-class requirements. Applies at set time only — existing passwords are never re-validated."
            disabled={!isAdmin}
          >
            <NumField
              value={Number(policy.min_length ?? 8)}
              min={8}
              max={64}
              unit="min chars"
              disabled={!isAdmin}
              onCommit={(v) => commitPolicy({ min_length: v })}
            />
            {([
              ["uppercase", "require_upper"],
              ["digit", "require_digit"],
              ["symbol", "require_symbol"],
            ] as [string, string][]).map(([label, key]) => (
              <span key={key} className="flex items-center gap-1.5">
                <span className="text-[11px] text-zinc-500">{label}</span>
                <Toggle on={!!(policy[key] as boolean)} onChange={(v) => commitPolicy({ [key]: v })} disabled={!isAdmin} />
              </span>
            ))}
            {admBy.password_policy && <SourceChip row={admBy.password_policy} />}
          </SetRow>
        </div>
        <SectionError msg={err["allow_open_signup"]} />
        <SectionError msg={err["password_policy"]} />
      </section>

      <section id="models" className="mb-7 scroll-mt-20">
        <div className="mb-1 flex items-center gap-2.5">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Models & digests</span>
          <Tier kind="admin" />
        </div>
        <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">Which brain summarizes, and how patiently — the default every user inherits</h2>
        {/* Provider API keys (docs/models-keys-plan.md) — write-only, admin-gated;
            a saved key wins over the env var and applies at decision time. */}
        <ProviderKeysPanel
          isAdmin={isAdmin}
          onView={(v) =>
            setCred(v ? Object.fromEntries(Object.entries(v.providers).map(([k, s]) => [k, s.set])) : {})
          }
        />
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 py-1">
          <SetRow
            title="Digest fallback chain"
            desc="Left → right; entries without credentials are skipped. Template digest is the offline floor."
            disabled={!isAdmin}
          >
            <ChainEditor cred={cred} value={String(admBy.digest_chain?.value ?? "")} disabled={!isAdmin} onCommit={(v) => putAdmin("digest_chain", v, () => setAdmRows((r) => r.map((x) => x.key === "digest_chain" ? { ...x, value: String(admBy.digest_chain?.value ?? "") } : x)))} />
            {admBy.digest_chain && <SourceChip row={admBy.digest_chain} />}
          </SetRow>
          <SetRow title="LLM timeout" desc="Per call, before the chain falls to the next provider." disabled={!isAdmin}>
            <NumField value={Number(admBy.llm_timeout_seconds?.value ?? 45)} min={1} max={300} unit="sec" disabled={!isAdmin} onCommit={(v) => putAdmin("llm_timeout_seconds", v, () => setAdmRows((r) => r.map((x) => x.key === "llm_timeout_seconds" ? { ...x, value: Number(admBy.llm_timeout_seconds?.value ?? 45) } : x)))} />
            {admBy.llm_timeout_seconds && <SourceChip row={admBy.llm_timeout_seconds} />}
          </SetRow>
          <SetRow title="Embedding timeout" desc="Semantic search; the local hash embedder is the offline floor." disabled={!isAdmin}>
            <NumField value={Number(admBy.embed_timeout_seconds?.value ?? 3)} min={0.5} max={60} unit="sec" disabled={!isAdmin} onCommit={(v) => putAdmin("embed_timeout_seconds", v, () => setAdmRows((r) => r.map((x) => x.key === "embed_timeout_seconds" ? { ...x, value: Number(admBy.embed_timeout_seconds?.value ?? 3) } : x)))} />
            {admBy.embed_timeout_seconds && <SourceChip row={admBy.embed_timeout_seconds} />}
          </SetRow>
        </div>
        <SectionError msg={err["digest_chain"]} />
        <SectionError msg={err["llm_timeout_seconds"]} />
        <SectionError msg={err["embed_timeout_seconds"]} />
      </section>

      <section id="sessions-behavior" className="mb-7 scroll-mt-20">
        <div className="mb-1 flex items-center gap-2.5">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Session behavior</span>
          <Tier kind="admin" />
        </div>
        <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">How long-lived hosts are split & reaped — affects every connection here</h2>
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 py-1">
          <SetRow title="Long-lived split gap" desc='Hosts that reuse one connection (LM Studio, IDEs) start a fresh logged session after this much silence — the knob behind those “lmstudio-mcp-server-session” rows.' disabled={!isAdmin}>
            <NumField value={Number(admBy.session_split_gap_seconds?.value ?? 600)} min={5} max={7 * 86400} unit="sec idle" disabled={!isAdmin} onCommit={(v) => putAdmin("session_split_gap_seconds", v, () => setAdmRows((r) => r.map((x) => x.key === "session_split_gap_seconds" ? { ...x, value: Number(admBy.session_split_gap_seconds?.value ?? 600) } : x)))} />
            {admBy.session_split_gap_seconds && <SourceChip row={admBy.session_split_gap_seconds} />}
          </SetRow>
          <SetRow title="Stale-session reaper" desc="Worker closes HTTP sessions idle past this (safety net; stdio closes at process exit)." disabled={!isAdmin}>
            <NumField value={Number(admBy.reaper_idle_seconds?.value ?? 900)} min={30} max={7 * 86400} unit="sec idle" disabled={!isAdmin} onCommit={(v) => putAdmin("reaper_idle_seconds", v, () => setAdmRows((r) => r.map((x) => x.key === "reaper_idle_seconds" ? { ...x, value: Number(admBy.reaper_idle_seconds?.value ?? 900) } : x)))} />
            {admBy.reaper_idle_seconds && <SourceChip row={admBy.reaper_idle_seconds} />}
          </SetRow>
        </div>
        <SectionError msg={err["session_split_gap_seconds"]} />
        <SectionError msg={err["reaper_idle_seconds"]} />
      </section>

      {/* The old "Tokens & auth" section (token_ttl_seconds + tokens_never_expire)
          was removed with the rotation machinery (docs/auth-redesign-plan.md §5.6):
          session + MCP tokens do not expire; the env DOKKAEBI_TOKEN_TTL_SECONDS
          remains solely as the Option B agent-token TTL default. */}

      <section id="storage" className="mb-7 scroll-mt-20">
        <div className="mb-1 flex items-center gap-2.5">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Storage & limits</span>
          <Tier kind="admin" />
        </div>
        <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">Bound growth on a SaaS deployment</h2>
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 py-1">
          <SetRow title="Max inline diff" desc="Larger diffs are truncated in the store and flagged on the card." disabled={!isAdmin}>
            <NumField value={Math.round(Number(admBy.diff_inline_max?.value ?? 262144) / 1024)} min={1} max={97656} unit="KB" disabled={!isAdmin} onCommit={(kb) => putAdmin("diff_inline_max", kb * 1024, () => setAdmRows((r) => r.map((x) => x.key === "diff_inline_max" ? { ...x, value: Number(admBy.diff_inline_max?.value ?? 262144) } : x)))} />
            {admBy.diff_inline_max && <SourceChip row={admBy.diff_inline_max} />}
          </SetRow>
          <SetRow title="Retention (events · sessions)" desc="TTL policy so a long-running deployment can bound growth.">
            <span className="rounded border border-zinc-700 bg-zinc-950 px-2 py-1 text-[11px] italic text-zinc-500">P2 — picker + worker purge job</span>
          </SetRow>
        </div>
        <SectionError msg={err["diff_inline_max"]} />
      </section>
    </>
  );
}
