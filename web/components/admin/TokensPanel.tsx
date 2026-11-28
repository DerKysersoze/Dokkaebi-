import type { TokenView } from "../../lib/api";
import { agoText, fmt, short, SectionError, Tier } from "./ui";

export function TokensPanel({
  tokens, newToken, onIssue, onRevoke, error,
}: {
  tokens: TokenView[];
  newToken: string | null;
  onIssue: () => void;
  onRevoke: (id: string) => void;
  error?: string;
}) {
  return (
    <section id="tokens" className="mb-9 scroll-mt-6">
      <div className="mb-1 flex items-center gap-2.5">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Your tokens</span>
        <Tier kind="you" />
      </div>
      <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">Keys that act as you — issue & revoke</h2>
      {newToken && (
        <div className="mb-3 rounded-lg border border-emerald-400/40 bg-emerald-400/10 px-3 py-2.5 text-[12px]">
          <b className="text-emerald-200">New token — shown once, copy it now:</b>
          <code className="ml-2 break-all font-mono text-[11.5px] text-emerald-100">{newToken}</code>
        </div>
      )}
      <div className="overflow-hidden rounded-xl border border-zinc-800 bg-zinc-950/60">
        <table className="w-full text-left text-[12.5px]">
          <thead>
            <tr className="border-b border-zinc-800/80 text-[10px] uppercase tracking-wider text-zinc-600">
              <th className="px-3 py-2 font-semibold">token</th>
              <th className="px-3 py-2 font-semibold">issued to</th>
              <th className="px-3 py-2 font-semibold">issued</th>
              <th className="px-3 py-2 font-semibold">expires</th>
              <th className="px-3 py-2 font-semibold">last used</th>
              <th className="w-[150px] px-3 py-2 text-right font-semibold" />
            </tr>
          </thead>
          <tbody>
            {tokens.map((t) => (
              <tr key={t.id} className="border-b border-zinc-800/40 last:border-b-0 hover:bg-zinc-900/50">
                <td className="px-3 py-2.5 font-mono text-[11.5px] text-zinc-400" title={t.id}>dkb_…{short(t.id)}</td>
                <td className="whitespace-nowrap px-3 py-2.5" title={t.subject}>
                  {t.agent_name ? (
                    <span className="text-violet-300">agent · {t.agent_name}</span>
                  ) : (
                    <span className="text-zinc-400">user · {(t.subject || "").replace(/^user:/, "")}</span>
                  )}
                </td>
                <td className="whitespace-nowrap px-3 py-2.5 text-zinc-400">{fmt(t.created_at, false)}</td>
                <td className="whitespace-nowrap px-3 py-2.5" title={t.expires_at || ""}>
                  {t.expires_at ? (
                    <span className="text-zinc-400">
                      {fmt(t.expires_at)} · in{" "}
                      {(() => {
                        const s = Math.max(60, Math.round((new Date(t.expires_at).getTime() - Date.now()) / 1000));
                        return s < 3600 ? `${Math.floor(s / 60)}m` : `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
                      })()}
                    </span>
                  ) : (
                    <span className="text-zinc-600">long-lived</span>
                  )}
                </td>
                <td className="whitespace-nowrap px-3 py-2.5">
                  {t.last_used_at ? (
                    <span className="text-zinc-400">{fmt(t.last_used_at)} · {agoText(t.last_used_at)}</span>
                  ) : (
                    <span className="text-zinc-600">never</span>
                  )}
                </td>
                <td className="whitespace-nowrap px-3 py-2.5 text-right">
                  <button
                    onClick={() => onRevoke(t.id)}
                    title="revoke — 409 if it is your last credential"
                    className="rounded-md border border-zinc-700 px-2 py-1 text-[11px] text-zinc-400 transition-colors hover:border-rose-500/60 hover:text-rose-300"
                  >
                    revoke
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-2.5 flex items-center gap-2">
        <button onClick={onIssue} className="rounded-md border border-zinc-700 px-2.5 py-1 text-[11px] text-zinc-300 transition-colors hover:border-zinc-500 hover:text-zinc-100">
          + new token (one per MCP client is the intended pattern)
        </button>
      </div>
      <SectionError msg={error} />
    </section>
  );
}
