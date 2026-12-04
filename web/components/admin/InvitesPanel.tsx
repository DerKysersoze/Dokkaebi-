import type { InviteCodeView } from "../../lib/api";
import { fmt, agoText, SectionError, Tier } from "./ui";

const STATUS_CLS: Record<InviteCodeView["status"], string> = {
  active: "border-emerald-400/40 bg-emerald-400/10 text-emerald-300",
  used: "border-sky-400/40 bg-sky-400/10 text-sky-300",
  expired: "border-zinc-700 bg-zinc-900 text-zinc-500",
};

export function InvitesPanel({
  invites, newCode, onMint, onRevoke, error,
}: {
  invites: InviteCodeView[];
  newCode: { code: string; expires_at: string } | null;
  onMint: () => void;
  onRevoke: (id: string) => void;
  error?: string;
}) {
  return (
    <section id="invites" className="mb-9 scroll-mt-20">
      <div className="mb-1 flex items-center gap-2.5">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Invite codes</span>
        <Tier kind="admin" />
      </div>
      <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">
        One-time signup codes — each opens exactly one new workspace, then dies (or in 7 days)
      </h2>

      {newCode && (
        <div className="mb-3 rounded-lg border border-emerald-400/40 bg-emerald-400/10 px-3 py-2.5 text-[12px]">
          <b className="text-emerald-200">New invite code — shown once, share it now (expires {fmt(newCode.expires_at)}):</b>
          <div className="mt-1.5 flex items-center gap-2">
            <code className="break-all font-mono text-[13px] tracking-wide text-emerald-100">{newCode.code}</code>
            <button
              onClick={() => navigator.clipboard?.writeText(newCode.code)}
              className="shrink-0 rounded-md border border-emerald-400/50 px-2 py-1 text-[11px] text-emerald-200 transition-colors hover:bg-emerald-400/20"
            >
              copy
            </button>
          </div>
          <p className="mt-1 text-[11px] text-emerald-300/70">Only its hash is stored — it can never be recovered after this moment.</p>
        </div>
      )}

      <div className="overflow-hidden rounded-xl border border-zinc-800 bg-zinc-950/60">
        <table className="w-full text-left text-[12.5px]">
          <thead>
            <tr className="border-b border-zinc-800/80 text-[10px] uppercase tracking-wider text-zinc-600">
              <th className="px-3 py-2 font-semibold">code</th>
              <th className="px-3 py-2 font-semibold">status</th>
              <th className="px-3 py-2 font-semibold">created</th>
              <th className="px-3 py-2 font-semibold">expires / used</th>
              <th className="px-3 py-2 font-semibold">used by</th>
              <th className="w-[90px] px-3 py-2 text-right font-semibold" />
            </tr>
          </thead>
          <tbody>
            {invites.length === 0 && (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[12px] text-zinc-600">
                  No invite codes yet — mint one and share it with the person creating their workspace.
                </td>
              </tr>
            )}
            {invites.map((inv) => (
              <tr key={inv.id} className="border-b border-zinc-800/40 last:border-b-0 hover:bg-zinc-900/50">
                <td className="px-3 py-2.5 font-mono text-[11.5px] text-zinc-500" title={inv.id}>
                  #{inv.id.slice(0, 6)}
                </td>
                <td className="px-3 py-2.5">
                  <span className={`whitespace-nowrap rounded border px-1.5 py-px text-[10px] font-bold uppercase tracking-wider ${STATUS_CLS[inv.status]}`}>
                    {inv.status}
                  </span>
                </td>
                <td className="whitespace-nowrap px-3 py-2.5 text-zinc-400">{fmt(inv.created_at)}</td>
                <td className="whitespace-nowrap px-3 py-2.5 text-zinc-400">
                  {inv.status === "used" && inv.used_at ? (
                    <span title="consumed at registration">used {agoText(inv.used_at)}</span>
                  ) : (
                    <span title={inv.expires_at || ""}>
                      {fmt(inv.expires_at, false)}
                      {inv.status === "expired" ? <span className="text-zinc-600"> · lapsed</span> : null}
                    </span>
                  )}
                </td>
                <td className="whitespace-nowrap px-3 py-2.5">
                  {inv.used_by ? <span className="text-sky-300">{inv.used_by}</span> : <span className="text-zinc-600">—</span>}
                </td>
                <td className="whitespace-nowrap px-3 py-2.5 text-right">
                  {inv.status === "active" && (
                    <button
                      onClick={() => onRevoke(inv.id)}
                      title="delete — the code becomes unusable; 409 if it was used meanwhile"
                      className="rounded-md border border-zinc-700 px-2 py-1 text-[11px] text-zinc-400 transition-colors hover:border-rose-500/60 hover:text-rose-300"
                    >
                      revoke
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-2.5 flex items-center gap-2">
        <button
          onClick={onMint}
          className="rounded-md border border-zinc-700 px-2.5 py-1 text-[11px] text-zinc-300 transition-colors hover:border-zinc-500 hover:text-zinc-100"
        >
          + mint invite code
        </button>
        <span className="text-[11px] text-zinc-600">
          One code = one workspace (username + password + code). The code is consumed at registration or after 7 days, whichever comes first.
        </span>
      </div>
      <SectionError msg={error} />
    </section>
  );
}
