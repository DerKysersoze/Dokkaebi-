import type { SettingRow } from "../../lib/api";
import { ChainEditor, NumField, SectionError, SetRow, SourceChip, Tier, Toggle } from "./ui";

export function DeploymentSettingsPanel({
  admBy, isAdmin, putAdmin, setAdmRows, err,
}: {
  admBy: Record<string, SettingRow>;
  isAdmin: boolean;
  putAdmin: (key: string, value: boolean | number | string | null, revert?: () => void) => Promise<void>;
  setAdmRows: React.Dispatch<React.SetStateAction<SettingRow[]>>;
  err: Record<string, string>;
}) {
  return (
    <>
      {!isAdmin && (
        <div className="mb-6 flex gap-2.5 rounded-lg border border-violet-400/35 bg-violet-400/[0.07] px-3 py-2.5 text-[12px] leading-relaxed text-violet-200">
          <span>⚿</span>
          <div>
            <b className="text-violet-100">Admin level.</b> Everything below writes <i>deployment-wide</i>, for every workspace. Without the admin role these rows are disabled — values stay readable, saves are blocked with 403 ({" "}
            <code className="font-mono text-[11px]">users.is_admin</code>; promote via <code className="font-mono text-[11px]">scripts/seed.py &lt;user&gt; --admin</code>).
          </div>
        </div>
      )}

      <section id="access" className="mb-7 scroll-mt-6">
        <div className="mb-1 flex items-center gap-2.5">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Access & signup</span>
          <Tier kind="admin" />
        </div>
        <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">Who can create a workspace at all</h2>
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 py-1">
          <SetRow title="Open signup" desc="Anyone can create a workspace + token (test mode). Off ⇒ login-only once real auth lands." disabled={!isAdmin}>
            <Toggle on={!!admBy.allow_open_signup?.value} onChange={(v) => putAdmin("allow_open_signup", v)} disabled={!isAdmin} />
            {admBy.allow_open_signup && <SourceChip row={admBy.allow_open_signup} />}
          </SetRow>
        </div>
        <SectionError msg={err["allow_open_signup"]} />
      </section>

      <section id="models" className="mb-7 scroll-mt-6">
        <div className="mb-1 flex items-center gap-2.5">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Models & digests</span>
          <Tier kind="admin" />
        </div>
        <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">Which brain summarizes, and how patiently — the default every user inherits</h2>
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 py-1">
          <SetRow
            title="Digest fallback chain"
            desc="Left → right; entries without credentials are skipped. Template digest is the offline floor."
            disabled={!isAdmin}
          >
            <ChainEditor value={String(admBy.digest_chain?.value ?? "")} disabled={!isAdmin} onCommit={(v) => putAdmin("digest_chain", v, () => setAdmRows((r) => r.map((x) => x.key === "digest_chain" ? { ...x, value: String(admBy.digest_chain?.value ?? "") } : x)))} />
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

      <section id="sessions-behavior" className="mb-7 scroll-mt-6">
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

      <section id="tokens-auth" className="mb-7 scroll-mt-6">
        <div className="mb-1 flex items-center gap-2.5">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Tokens & auth</span>
          <Tier kind="admin" />
        </div>
        <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">How long issued tokens live — user logins and agent mints alike</h2>
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 py-1">
          <SetRow title="Never expire" desc="Newly issued tokens (user + agent alike) live until rotated or revoked — minted with no expiry. Already-issued tokens keep their own expiry. While on, the TTL below is ignored." disabled={!isAdmin}>
            <Toggle on={!!admBy.tokens_never_expire?.value} onChange={(v) => putAdmin("tokens_never_expire", v)} disabled={!isAdmin} />
            {admBy.tokens_never_expire && <SourceChip row={admBy.tokens_never_expire} />}
          </SetRow>
          <SetRow title="Token TTL" desc="Newly issued tokens expire after this (default 1 h). Already-issued tokens keep their own expiry; expiry is enforced at auth, the worker purges the rows." disabled={!isAdmin || !!admBy.tokens_never_expire?.value}>
            <NumField value={Number(admBy.token_ttl_seconds?.value ?? 3600)} min={60} max={2592000} unit="sec" disabled={!isAdmin || !!admBy.tokens_never_expire?.value} onCommit={(v) => putAdmin("token_ttl_seconds", v, () => setAdmRows((r) => r.map((x) => x.key === "token_ttl_seconds" ? { ...x, value: Number(admBy.token_ttl_seconds?.value ?? 3600) } : x)))} />
            {admBy.token_ttl_seconds && <SourceChip row={admBy.token_ttl_seconds} />}
          </SetRow>
        </div>
        <SectionError msg={err["tokens_never_expire"]} />
        <SectionError msg={err["token_ttl_seconds"]} />
      </section>

      <section id="storage" className="mb-7 scroll-mt-6">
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
