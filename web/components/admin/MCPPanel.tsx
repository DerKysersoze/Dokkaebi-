"use client";

/**
 * MCP panel — the modal behind the "MCP" button in the user cluster
 * (UserCluster.tsx; docs/auth-redesign-plan.md §5.5, requirement 4).
 *
 * Normal mode — "Your MCP tokens":
 *   · metadata-only list (masked id, issued, last used — keys are stored
 *     sha256-only and NEVER returned by the API);
 *   · generate → shown EXACTLY ONCE: value masked as `••••••••`,
 *     click-to-reveal + copy + the Q1 warning (plan §8);
 *   · per-row self-revoke (no reason required — the owner's own credential;
 *     tokens coexist, so there is no self-lockout).
 *   · the revocation AUDIT for this workspace (who revoked, why, via_view_as)
 *     is shown to the owner ("surfaced to the affected user", plan §4.4) —
 *     empty until an admin revokes on their behalf.
 *
 * View-as mode (me.viewing_as set — an admin viewing a workspace):
 *   · "Revoke {user}'s MCP tokens (security action)" — the target's rows
 *     (the view-as principal IS the target workspace);
 *   · NO generate (an admin never mints a token for someone);
 *   · per-row revoke → REQUIRED reason (≥5 chars) → the single deps.py
 *     view-as carve-out (DELETE /api/v1/admin/users/{id}/tokens/{tid}) →
 *     success box shows the audit entry (reason, via_view_as, who).
 *   · an admin never sees any raw token value in either mode.
 */
import { useCallback, useEffect, useState } from "react";
import { api, Me, McpTokenView, TokenRevocationView } from "../../lib/api";
import { agoText, fmt, SectionError } from "./ui";
import { Icon } from "../chrome/icons";

const MASK = "••••••••";
const Q1_WARNING =
  "Shown once — save it now. It cannot be recovered later; if you lose it, you must issue a new token.";

export function MCPPanel({ me, onClose }: { me: Me | null; onClose: () => void }) {
  const viewingAs = !!me?.viewing_as; // admin viewing a workspace (amber-banner context)
  const [tokens, setTokens] = useState<McpTokenView[]>([]);
  const [revocations, setRevocations] = useState<TokenRevocationView[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  // generate → shown once
  const [newToken, setNewToken] = useState<string | null>(null);
  const [revealed, setRevealed] = useState(false);
  const [copied, setCopied] = useState(false);
  // admin on-behalf revoke (view-as mode) — required reason
  const [reasonFor, setReasonFor] = useState<McpTokenView | null>(null);
  const [reason, setReason] = useState("");
  const [reasonErr, setReasonErr] = useState("");
  const [lastAudit, setLastAudit] = useState<TokenRevocationView | null>(null);

  const load = useCallback(async () => {
    if (!me) return; // identity not resolved yet — the panel renders empty
    try {
      setErr("");
      const t = await api.mcpTokens();
      setTokens(t.tokens);
      // Audit trail (plan §4.4): readable by the owner (this workspace), an
      // admin (any workspace), or a view-as session of this workspace — the
      // backend gate covers all MCPPanel contexts, so always load it.
      const r = await api.adminTokenRevocations(me?.user_id);
      setRevocations(r.revocations);
    } catch (e: any) {
      if (e.auth) {
        location.href = "/";
        return;
      }
      setErr(e.message || String(e));
    }
  }, [me?.user_id]);

  useEffect(() => {
    load();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [load, onClose]);

  async function generate() {
    setBusy(true);
    setErr("");
    try {
      const r = await api.createMcpToken();
      setNewToken(r.token);
      setRevealed(false);
      setCopied(false);
      setTokens((await api.mcpTokens()).tokens);
    } catch (e: any) {
      if (e.auth) {
        location.href = "/";
        return;
      }
      setErr(e.message || String(e));
    } finally {
      setBusy(false);
    }
  }

  function copyToken() {
    if (!newToken) return;
    navigator.clipboard?.writeText(newToken);
    setCopied(true);
  }

  async function selfRevoke(id: string) {
    if (!confirm("Revoke this MCP token? Any client using it stops working immediately. You can issue a new one anytime.")) return;
    setBusy(true);
    setErr("");
    try {
      await api.revokeMcpToken(id);
      setTokens((await api.mcpTokens()).tokens);
    } catch (e: any) {
      if (e.auth) {
        location.href = "/";
        return;
      }
      setErr(e.message || String(e));
    } finally {
      setBusy(false);
    }
  }

  function openReason(t: McpTokenView) {
    setReasonFor(t);
    setReason("");
    setReasonErr("");
  }

  async function submitAdminRevoke() {
    if (!me || !reasonFor) return;
    const r = reason.trim();
    if (r.length < 5) {
      setReasonErr("A reason of at least 5 characters is required — it is audit-logged.");
      return;
    }
    setBusy(true);
    setReasonErr("");
    try {
      await api.adminRevokeUserToken(me.user_id, reasonFor.id, r);
      setReasonFor(null);
      setTokens((await api.mcpTokens()).tokens);
      // pull the fresh audit entry (newest first) for the success box
      const a = await api.adminTokenRevocations(me.user_id);
      setRevocations(a.revocations);
      setLastAudit(a.revocations[0] || null);
    } catch (e: any) {
      if (e.auth) {
        location.href = "/";
        return;
      }
      setReasonErr(e.message || String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
      onClick={onClose}
    >
      <div
        className="max-h-[85vh] w-full max-w-xl overflow-y-auto rounded-xl border border-zinc-700 bg-zinc-900 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-zinc-800 px-4 py-3">
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
              {viewingAs ? "view-as · security action" : "your workspace"}
            </div>
            <h2 className="text-[15px] font-semibold text-zinc-100">
              {viewingAs ? (
                <>
                  Revoke <span className="font-mono">{me?.username}</span>&rsquo;s MCP tokens
                </>
              ) : (
                "MCP tokens"
              )}
            </h2>
          </div>
          <button
            onClick={onClose}
            aria-label="close"
            className="rounded-md border border-zinc-700 px-2 py-1 text-xs text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200"
          >
            <Icon name="x" size={13} />
          </button>
        </div>

        <div className="space-y-4 px-4 py-4">
          <p className="text-[11.5px] leading-relaxed text-zinc-500">
            {viewingAs
              ? "Read-only session: you cannot see any token value — only revoke it on behalf (a reason is required and audit-logged). The target keeps working until it re-issues."
              : "MCP tokens authenticate your MCP clients (stdio + streamable-HTTP). They do not expire; revoke one here and issue a new one instead. Each key is shown only once — at the moment it is created."}
          </p>

          {/* shown once — generate (normal mode only) */}
          {newToken && (
            <div className="rounded-lg border border-emerald-400/40 bg-emerald-400/10 px-3 py-2.5 text-[12px]">
              <b className="text-emerald-200">New MCP token:</b>
              <div className="mt-1.5 flex items-center gap-2">
                {revealed ? (
                  <code className="break-all font-mono text-[12.5px] text-emerald-100">{newToken}</code>
                ) : (
                  <span className="font-mono text-[12.5px] tracking-widest text-zinc-400">{MASK}</span>
                )}
                <button
                  onClick={() => setRevealed(!revealed)}
                  className="shrink-0 rounded-md border border-emerald-400/50 px-2 py-1 text-[11px] text-emerald-200 transition-colors hover:bg-emerald-400/20"
                >
                  {revealed ? "hide" : "reveal"}
                </button>
                <button
                  onClick={copyToken}
                  className="shrink-0 rounded-md border border-emerald-400/50 px-2 py-1 text-[11px] text-emerald-200 transition-colors hover:bg-emerald-400/20"
                >
                  {copied ? "copied ✓" : "copy"}
                </button>
              </div>
              <p className="mt-1.5 text-[11px] leading-relaxed text-amber-300/90">⚠ {Q1_WARNING}</p>
            </div>
          )}

          {/* admin on-behalf revoke — success shows the audit entry */}
          {lastAudit && viewingAs && (
            <div className="rounded-lg border border-violet-400/40 bg-violet-400/10 px-3 py-2.5 text-[12px]">
              <b className="text-violet-200">
                Revoked <span className="font-mono">#{lastAudit.token_id.slice(0, 8)}</span> on behalf — audit entry:
              </b>
              <p className="mt-1 text-[11.5px] leading-relaxed text-violet-300/80">
                reason: <span className="text-violet-100">{lastAudit.reason}</span> · by{" "}
                <span className="font-mono text-violet-100">{lastAudit.revoked_by_username || lastAudit.revoked_by}</span> ·{" "}
                {lastAudit.via_view_as ? "via view-as session" : "direct admin session"} · {fmt(lastAudit.revoked_at)}
              </p>
            </div>
          )}

          {/* the token list — metadata only, both modes */}
          <div className="overflow-hidden rounded-xl border border-zinc-800 bg-zinc-950/60">
            <table className="w-full text-left text-[12.5px]">
              <thead>
                <tr className="border-b border-zinc-800/80 text-[10px] uppercase tracking-wider text-zinc-600">
                  <th className="px-3 py-2 font-semibold">token</th>
                  <th className="px-3 py-2 font-semibold">issued</th>
                  <th className="px-3 py-2 font-semibold">last used</th>
                  <th className="w-[110px] px-3 py-2 text-right font-semibold" />
                </tr>
              </thead>
              <tbody>
                {tokens.length === 0 && (
                  <tr>
                    <td colSpan={4} className="px-3 py-6 text-center text-[12px] text-zinc-600">
                      {viewingAs ? "This workspace has no MCP tokens." : "No MCP tokens yet — generate one for your first MCP client."}
                    </td>
                  </tr>
                )}
                {tokens.map((t) => (
                  <tr key={t.id} className="border-b border-zinc-800/40 last:border-b-0 hover:bg-zinc-900/50">
                    <td className="px-3 py-2.5 font-mono text-[11.5px] text-zinc-400" title={t.id}>
                      dkb_…#{t.id.slice(0, 6)}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-zinc-400">{fmt(t.created_at)}</td>
                    <td className="whitespace-nowrap px-3 py-2.5">
                      {t.last_used_at ? (
                        <span className="text-zinc-400">
                          {fmt(t.last_used_at)} · {agoText(t.last_used_at)}
                        </span>
                      ) : (
                        <span className="text-zinc-600">never</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-right">
                      <button
                        onClick={() => (viewingAs ? openReason(t) : selfRevoke(t.id))}
                        disabled={busy}
                        title={viewingAs ? "revoke on behalf — a reason is required (audit-logged)" : "revoke this token"}
                        className="rounded-md border border-zinc-700 px-2 py-1 text-[11px] text-zinc-400 transition-colors hover:border-rose-500/60 hover:text-rose-300 disabled:opacity-40"
                      >
                        revoke
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {!viewingAs && (
            <div className="flex items-center gap-2">
              <button
                onClick={generate}
                disabled={busy}
                className="rounded-md border border-zinc-700 px-2.5 py-1 text-[11px] text-zinc-300 transition-colors hover:border-emerald-400/50 hover:text-emerald-200 disabled:opacity-40"
              >
                {busy ? "…" : "+ generate new MCP token"}
              </button>
              <span className="text-[11px] text-zinc-600">one per client is the intended pattern</span>
            </div>
          )}

          {/* revocation audit — this workspace (normal: the owner's · view-as: the target's) */}
          {me?.user_id && (
            <div>
              <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                Revocation audit <span className="normal-case text-zinc-600">(who / when / why — metadata only)</span>
              </div>
              {revocations.length === 0 ? (
                <p className="text-[11.5px] text-zinc-600">No tokens have been revoked on behalf of this workspace.</p>
              ) : (
                <div className="overflow-hidden rounded-lg border border-zinc-800">
                  {revocations.slice(0, 10).map((r) => (
                    <div key={r.id} className="border-b border-zinc-800/60 px-3 py-2 text-[11.5px] last:border-b-0">
                      <span className="font-mono text-zinc-500">#{r.token_id.slice(0, 8)}</span>{" "}
                      <span className="text-zinc-400">
                        ({r.token_type}) by <span className="font-mono text-zinc-300">{r.revoked_by_username || r.revoked_by}</span>
                        {r.via_view_as && (
                          <span className="ml-1 rounded border border-violet-400/40 bg-violet-400/10 px-1 py-px text-[9.5px] font-bold uppercase tracking-wider text-violet-300">
                            view-as
                          </span>
                        )}{" "}
                        · {fmt(r.revoked_at)}
                      </span>
                      <p className="mt-0.5 text-zinc-500">reason: {r.reason}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          <SectionError msg={err} />
        </div>
      </div>

      {/* required-reason modal (view-as on-behalf revoke) */}
      {reasonFor && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/70 p-4" onClick={() => !busy && setReasonFor(null)}>
          <div className="w-full max-w-md rounded-xl border border-rose-500/40 bg-zinc-900 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <div className="border-b border-zinc-800 px-4 py-3">
              <h3 className="text-[14px] font-semibold text-rose-200">
                Revoke <span className="font-mono">#{reasonFor.id.slice(0, 8)}</span> on behalf
              </h3>
              <p className="mt-0.5 text-[11px] leading-relaxed text-zinc-500">
                Security action — a reason is required and audit-logged (who / when / why). This cannot be undone.
              </p>
            </div>
            <div className="space-y-3 px-4 py-3">
              <textarea
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                rows={3}
                placeholder="why is this token being revoked? (min 5 characters)"
                className="w-full rounded-md border border-zinc-700 bg-zinc-950 px-2.5 py-2 text-xs text-zinc-200 outline-none focus:border-rose-400/60"
              />
              {reasonErr && <p className="text-[11px] text-rose-400">{reasonErr}</p>}
              <div className="flex justify-end gap-2">
                <button
                  onClick={() => setReasonFor(null)}
                  disabled={busy}
                  className="rounded-md border border-zinc-700 px-2.5 py-1 text-[11px] text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200 disabled:opacity-40"
                >
                  cancel
                </button>
                <button
                  onClick={submitAdminRevoke}
                  disabled={busy || reason.trim().length < 5}
                  className="rounded-md bg-rose-500/80 px-2.5 py-1 text-[11px] font-semibold text-zinc-950 transition-colors hover:bg-rose-400 disabled:opacity-40"
                >
                  {busy ? "…" : "revoke (audit-logged)"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
