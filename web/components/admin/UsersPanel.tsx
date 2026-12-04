import { Fragment, useState } from "react";
import type { AdminUserView, ResetOtpTicket, ViewAsTicket, SettingRow, AgentCredentialView, TokenRevocationView } from "../../lib/api";
import { fmt, Tier, SectionError } from "./ui";

export type UserDetails = {
  settings: SettingRow[]; // effective values + provenance (USER_KEYS hold no secrets)
  credentials: AgentCredentialView[]; // metadata only — the secret is stored sha256-only, never returned
  revocations: TokenRevocationView[]; // token_revocations audit trail (plan §4.4) — who/when/why/via_view_as
};

/**
 * Admin console → Users section (docs/mockups/admin-users/README.md).
 * Presentational — the page owns state + API calls (same contract as InvitesPanel):
 *   1 · reset password — one-time OTP shown once; admin's kill-live-tokens toggle
 *   2 · view-as        — 2 h read-only token shown once; "enter view-as" switches
 *                        this session into the target workspace (banner + exit)
 *   3 · details        — target's settings + credential metadata + token revocation
 *                        audit; admin can revoke the credential (never see/rotate the
 *                        secret). On-behalf TOKEN revocation happens inside the
 *                        view-as session's MCP panel (UserCluster → MCPPanel,
 *                        docs/auth-redesign-plan.md §5.5) — admins never see any
 *                        token value here.
 */
export function UsersPanel({
  users, error, otpTicket, viewAsTicket, details, detailsBusy,
  onMintOtp, onIssueViewAs, onEnterViewAs, onOpenDetails, onRevokeCred,
}: {
  users: AdminUserView[];
  error?: string;
  otpTicket: ResetOtpTicket | null;
  viewAsTicket: ViewAsTicket | null;
  details: Record<string, UserDetails>;
  detailsBusy: Record<string, boolean>;
  onMintOtp: (userId: string, killLiveTokens: boolean) => void;
  onIssueViewAs: (userId: string) => void;
  onEnterViewAs: (token: string) => void;
  onOpenDetails: (userId: string) => void;
  onRevokeCred: (userId: string, agentId: string) => void;
}) {
  // Inline reset form (per row): which user + the admin's toggle choice.
  const [resetting, setResetting] = useState<string | null>(null);
  const [kill, setKill] = useState(true);

  return (
    <section id="users" className="mb-9 scroll-mt-20">
      <div className="mb-1 flex items-center gap-2.5">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Users</span>
        <Tier kind="admin" />
      </div>
      <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">
        Reset passwords · view a workspace read-only · inspect settings & credentials
      </h2>

      {otpTicket && (
        <div className="mb-3 rounded-lg border border-emerald-400/40 bg-emerald-400/10 px-3 py-2.5 text-[12px]">
          <b className="text-emerald-200">
            Reset code for <span className="font-mono">{otpTicket.username}</span> — shown once, share it now (expires {fmt(otpTicket.expires_at)}):
          </b>
          <div className="mt-1.5 flex items-center gap-2">
            <code className="break-all font-mono text-[13px] tracking-wide text-emerald-100">{otpTicket.otp}</code>
            <button
              onClick={() => navigator.clipboard?.writeText(otpTicket.otp)}
              className="shrink-0 rounded-md border border-emerald-400/50 px-2 py-1 text-[11px] text-emerald-200 transition-colors hover:bg-emerald-400/20"
            >
              copy
            </button>
          </div>
          <p className="mt-1 text-[11px] leading-relaxed text-emerald-300/70">
            Only its hash is stored — it can never be recovered after this moment. It works exactly once.
            {otpTicket.kill_live_tokens
              ? " Their live session + MCP tokens are invalidated when they use it (security invalidation — the explicit kill switch, docs/auth-redesign-plan.md §4.5)."
              : " Their live tokens keep working (tokens coexist; invalidating them is the toggle's only effect)."}
          </p>
        </div>
      )}

      {viewAsTicket && (
        <div className="mb-3 rounded-lg border border-violet-400/40 bg-violet-400/10 px-3 py-2.5 text-[12px]">
          <b className="text-violet-200">
            Read-only view-as token for <span className="font-mono">{viewAsTicket.username}</span> — shown once (expires {fmt(viewAsTicket.expires_at)}):
          </b>
          <div className="mt-1.5 flex items-center gap-2">
            <code className="break-all font-mono text-[12px] text-violet-100">{viewAsTicket.token}</code>
            <button
              onClick={() => navigator.clipboard?.writeText(viewAsTicket.token)}
              className="shrink-0 rounded-md border border-violet-400/50 px-2 py-1 text-[11px] text-violet-200 transition-colors hover:bg-violet-400/20"
            >
              copy
            </button>
            <button
              onClick={() => onEnterViewAs(viewAsTicket.token)}
              className="shrink-0 rounded-md bg-violet-400/80 px-2 py-1 text-[11px] font-semibold text-zinc-950 transition-colors hover:bg-violet-300"
            >
              enter view-as →
            </button>
          </div>
          <p className="mt-1 text-[11px] leading-relaxed text-violet-300/70">
            Every write with this token 403s (read-only). Only its hash is stored — it can never be recovered after this moment.
          </p>
        </div>
      )}

      <div className="overflow-hidden rounded-xl border border-zinc-800 bg-zinc-950/60">
        <table className="w-full text-left text-[12.5px]">
          <thead>
            <tr className="border-b border-zinc-800/80 text-[10px] uppercase tracking-wider text-zinc-600">
              <th className="px-3 py-2 font-semibold">user</th>
              <th className="px-3 py-2 font-semibold">role</th>
              <th className="px-3 py-2 font-semibold">password</th>
              <th className="px-3 py-2 font-semibold">created</th>
              <th className="px-3 py-2 text-right font-semibold">actions</th>
            </tr>
          </thead>
          <tbody>
            {users.length === 0 && (
              <tr>
                <td colSpan={5} className="px-3 py-6 text-center text-[12px] text-zinc-600">
                  No users yet — the first workspace appears here the moment it is created.
                </td>
              </tr>
            )}
            {users.map((usr) => {
              const d = details[usr.id];
              const showReset = resetting === usr.id;
              return (
                <Fragment key={usr.id}>
                  {/* main row */}
                  <tr className="border-b border-zinc-800/40 hover:bg-zinc-900/50">
                    <td className="px-3 py-2.5 font-mono text-[12.5px] text-zinc-200">{usr.username}</td>
                    <td className="px-3 py-2.5">
                      {usr.is_admin ? (
                        <span className="rounded border border-violet-400/40 bg-violet-400/10 px-1.5 py-px text-[10px] font-bold uppercase tracking-wider text-violet-300">admin</span>
                      ) : (
                        <span className="text-zinc-500">member</span>
                      )}
                    </td>
                    <td className="px-3 py-2.5">
                      {usr.has_password ? (
                        usr.must_change_password ? (
                          <span title="must set a new password on first login" className="text-amber-300">set · change required</span>
                        ) : (
                          <span className="text-zinc-400">set</span>
                        )
                      ) : (
                        <span title="legacy token-only account — a reset sets its first password" className="text-zinc-500">token-only</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-zinc-400">{fmt(usr.created_at)}</td>
                    <td className="whitespace-nowrap px-3 py-2 text-right">
                      <button onClick={() => { setResetting(showReset ? null : usr.id); setKill(true); }} className="rounded-md border border-zinc-700 px-2 py-1 text-[11px] text-zinc-300 transition-colors hover:bg-zinc-800">
                        {showReset ? "close" : "reset pw"}
                      </button>{" "}
                      <button onClick={() => onIssueViewAs(usr.id)} className="rounded-md border border-violet-500/40 px-2 py-1 text-[11px] text-violet-300 transition-colors hover:bg-violet-500/15">
                        view as
                      </button>{" "}
                      <button
                        onClick={() => onOpenDetails(usr.id)}
                        className="rounded-md border border-zinc-700 px-2 py-1 text-[11px] text-zinc-300 transition-colors hover:bg-zinc-800"
                      >
                        {d ? "hide details" : "details"}
                      </button>
                    </td>
                  </tr>

                  {/* inline reset form (the admin's kill-live-tokens toggle happens BEFORE mint) */}
                  {showReset && (
                    <tr className="border-b border-zinc-800/40 bg-zinc-900/40">
                      <td colSpan={5} className="px-3 py-2.5">
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                          <label className="flex cursor-pointer items-center gap-2 text-[12px] text-zinc-300">
                            <input type="checkbox" checked={kill} onChange={(e) => setKill(e.target.checked)} className="accent-emerald-400" />
                            <span>
                              invalidate <span className="font-mono text-zinc-200">{usr.username}</span>&rsquo;s live tokens when the code is used
                              <span className="ml-1 text-zinc-500">(session + MCP tokens die; a pure security kill — tokens coexist, so this frees nothing)</span>
                            </span>
                          </label>
                          <button
                            onClick={() => { onMintOtp(usr.id, kill); setResetting(null); }}
                            className="rounded-md bg-emerald-400/80 px-2.5 py-1 text-[11px] font-semibold text-zinc-950 transition-colors hover:bg-emerald-300"
                          >
                            generate one-time code
                          </button>
                          <span className="text-[11px] text-zinc-500">
                            {usr.has_password
                              ? "They redeem it on the login screen: code in the password field + new password."
                              : "This is a token-only account — redeeming the code sets its FIRST password."}
                          </span>
                        </div>
                      </td>
                    </tr>
                  )}

                  {/* details: settings + credentials (lazy-loaded by the page) */}
                  {d && (
                    <tr className="border-b border-zinc-800/40 bg-zinc-900/30 align-top">
                      <td colSpan={5} className="space-y-3 px-3 py-3">
                        <div>
                          <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                            {usr.username}&rsquo;s settings <span className="normal-case text-zinc-600">(effective values — no secrets in user settings)</span>
                          </div>
                          <table className="w-full text-left text-[12px]">
                            <tbody>
                              {d.settings.map((r) => (
                                <tr key={r.key} className="border-t border-zinc-800/40 first:border-t-0">
                                  <td className="py-1.5 pr-3 font-mono text-[11.5px] text-zinc-400">{r.key}</td>
                                  <td className="py-1.5 pr-3 text-zinc-200">{JSON.stringify(r.value)}</td>
                                  <td className="py-1.5 text-[10.5px] uppercase tracking-wider text-zinc-500">
                                    {r.source === "saved" ? "saved" : `env default ${JSON.stringify(r.default)}`}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                        <div>
                          <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                            {usr.username}&rsquo;s token revocations <span className="normal-case text-zinc-600">(audit trail — who / when / why; no token values exist to show)</span>
                          </div>
                          {d.revocations.length === 0 ? (
                            <p className="py-1.5 text-[11.5px] text-zinc-600">No tokens have been revoked on behalf of this workspace.</p>
                          ) : (
                            <table className="w-full text-left text-[12px]">
                              <thead>
                                <tr className="text-[10px] uppercase tracking-wider text-zinc-600">
                                  <th className="py-1 pr-3 font-semibold">token</th>
                                  <th className="py-1 pr-3 font-semibold">type</th>
                                  <th className="py-1 pr-3 font-semibold">revoked by</th>
                                  <th className="py-1 pr-3 font-semibold">when</th>
                                  <th className="py-1 pr-3 font-semibold">via</th>
                                  <th className="py-1 font-semibold">reason</th>
                                </tr>
                              </thead>
                              <tbody>
                                {d.revocations.map((r) => (
                                  <tr key={r.id} className="border-t border-zinc-800/40">
                                    <td className="py-1.5 pr-3 font-mono text-[11.5px] text-zinc-400" title={r.token_id}>#{r.token_id.slice(0, 8)}</td>
                                    <td className="py-1.5 pr-3 text-zinc-500">{r.token_type}</td>
                                    <td className="py-1.5 pr-3 font-mono text-[11.5px] text-zinc-300">{r.revoked_by_username || r.revoked_by}</td>
                                    <td className="whitespace-nowrap py-1.5 pr-3 text-zinc-500">{fmt(r.revoked_at)}</td>
                                    <td className="py-1.5 pr-3">
                                      {r.via_view_as ? (
                                        <span className="rounded border border-violet-400/40 bg-violet-400/10 px-1.5 py-px text-[9.5px] font-bold uppercase tracking-wider text-violet-300">view-as</span>
                                      ) : (
                                        <span className="text-zinc-600">direct</span>
                                      )}
                                    </td>
                                    <td className="py-1.5 text-zinc-400">{r.reason}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          )}
                        </div>
                        <div>
                          <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                            {usr.username}&rsquo;s agent credentials <span className="normal-case text-zinc-600">(secret stored sha256-only — never shown; you can revoke it)</span>
                          </div>
                          {d.credentials.length === 0 ? (
                            <p className="py-1.5 text-[11.5px] text-zinc-600">No agents registered for this workspace.</p>
                          ) : (
                            <table className="w-full text-left text-[12px]">
                              <thead>
                                <tr className="text-[10px] uppercase tracking-wider text-zinc-600">
                                  <th className="py-1 pr-3 font-semibold">agent</th>
                                  <th className="py-1 pr-3 font-semibold">credential</th>
                                  <th className="py-1 pr-3 font-semibold">last used</th>
                                  <th className="py-1 text-right font-semibold" />
                                </tr>
                              </thead>
                              <tbody>
                                {d.credentials.map((c) => (
                                  <tr key={c.agent_id} className="border-t border-zinc-800/40">
                                    <td className="py-1.5 pr-3 font-mono text-[11.5px] text-zinc-300">{c.agent_name}</td>
                                    <td className="py-1.5 pr-3">
                                      {c.has_credential ? (
                                        <span className="text-zinc-400" title={c.credential_created_at ? `created ${c.credential_created_at}` : ""}>
                                          {c.credential_name || "active"} · since {c.credential_created_at ? fmt(c.credential_created_at) : "—"}
                                        </span>
                                      ) : (
                                        <span className="text-zinc-600">none (revoked?)</span>
                                      )}
                                    </td>
                                    <td className="py-1.5 pr-3 text-zinc-500">{c.credential_last_used_at ? fmt(c.credential_last_used_at) : "never"}</td>
                                    <td className="py-1.5 text-right">
                                      {c.has_credential && (
                                        <button
                                          onClick={() => onRevokeCred(usr.id, c.agent_id)}
                                          className="rounded-md border border-rose-500/50 px-2 py-1 text-[11px] text-rose-300 transition-colors hover:bg-rose-500/15"
                                        >
                                          revoke secret
                                        </button>
                                      )}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          )}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>

      <SectionError msg={error} />
    </section>
  );
}
