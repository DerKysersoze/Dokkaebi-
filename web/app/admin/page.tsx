"use client";

/**
 * /admin — route console (Proposal B, selected 2026-11-21).
 * docs/mockups/admin-area/README.md · mockup: proposal-b-route.html
 *
 * One scroll, left nav anchors:
 *   Console · everyone      Status · Connections (the home of MCP sessions)
 *   You · user-level        Board & display · Digest preference · Your tokens
 *   Deployment · admin      Access & signup · Models & digests · Session behavior
 *                           · Storage & limits  (writes 403 without users.is_admin;
 *                           values stay readable — env stays the ops default)
 *
 * Sections live in web/components/admin/*.tsx — this file is the container:
 * state, derived data, writes, and the page shell (header / nav / footer).
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { api, token, enterViewAs, Me, MCPSession, MCPSessionCall, Overview, SettingRow, TokenView, InviteCodeView, AdminUserView, ResetOtpTicket, ViewAsTicket } from "../../lib/api";
import { useShell } from "../../components/AppShell";
import { UserCluster } from "../../components/UserCluster";
import { OverviewPanel } from "../../components/admin/OverviewPanel";
import { ConnectionsPanel } from "../../components/admin/ConnectionsPanel";
import { YouSettingsPanel } from "../../components/admin/YouSettingsPanel";
import { TokensPanel } from "../../components/admin/TokensPanel";
import { InvitesPanel } from "../../components/admin/InvitesPanel";
import { UsersPanel, UserDetails } from "../../components/admin/UsersPanel";
import { DeploymentSettingsPanel } from "../../components/admin/DeploymentSettingsPanel";

export default function AdminConsole() {
  const { me: shellMe } = useShell();
  const [me, setMe] = useState<Me | null>(shellMe);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [allSessions, setAllSessions] = useState<MCPSession[]>([]);
  const [myRows, setMyRows] = useState<SettingRow[]>([]);
  const [admRows, setAdmRows] = useState<SettingRow[]>([]);
  const [tokens, setTokens] = useState<TokenView[]>([]);
  const [newToken, setNewToken] = useState<string | null>(null);
  // Invite codes (admin tier only — 403 for members; docs/mockups/invite-codes/README.md)
  const [invites, setInvites] = useState<InviteCodeView[]>([]);
  const [newInvite, setNewInvite] = useState<{ code: string; expires_at: string } | null>(null);
  // User-admin section (admin tier; docs/mockups/admin-users/README.md)
  const [users, setUsers] = useState<AdminUserView[]>([]);
  const [otpTicket, setOtpTicket] = useState<ResetOtpTicket | null>(null);
  const [viewAsTicket, setViewAsTicket] = useState<ViewAsTicket | null>(null);
  const [details, setDetails] = useState<Record<string, UserDetails>>({});
  const [detailsBusy, setDetailsBusy] = useState<Record<string, boolean>>({});

  // Connections filters (client-side — one fetch, instant chips)
  const [stateF, setStateF] = useState<"all" | "live" | "ended">("all");
  const [clientQ, setClientQ] = useState("");
  const [showHidden, setShowHidden] = useState(false);

  // P1 per-connection call log (docs/session-capture.md) — lazy-fetched on expand.
  const [callLogs, setCallLogs] = useState<Record<string, MCPSessionCall[]>>({});
  const [callsBusyId, setCallsBusyId] = useState<string | null>(null);

  const [err, setErr] = useState<Record<string, string>>({}); // section → message
  const isAdmin = !!me?.is_admin;

  useEffect(() => {
    if (!token()) location.href = "/"; // the board owns the login screen
  }, []);

  const loadAll = useCallback(async () => {
    try {
      setErr({});
      const [m, ov, sess, my, adm, tk] = await Promise.all([
        api.me(),
        api.overview(),
        api.adminSessions("?state=all&limit=100&include_hidden=true"),
        api.mySettings(),
        api.adminSettings(),
        api.tokens(),
      ]);
      setMe(m);
      setOverview(ov);
      setAllSessions(sess.sessions);
      setMyRows(my.settings);
      setAdmRows(adm.settings);
      setTokens(tk.tokens);
      if (m.is_admin) {
        try {
          setInvites((await api.invites()).invites);
        } catch (e: any) {
          setErr((x) => ({ ...x, invites: e.message || String(e) }));
        }
        try {
          setUsers((await api.adminUsers()).users);
        } catch (e: any) {
          setErr((x) => ({ ...x, users: e.message || String(e) }));
        }
      }
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      setErr({ general: e.message || String(e) });
    }
  }, []);

  useEffect(() => {
    loadAll();
    // deep link from the board's glance strip (/admin#connections …)
    const t = setTimeout(() => {
      if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView({ behavior: "smooth" });
    }, 60);
    return () => clearTimeout(t);
  }, [loadAll]);

  // ---- derived: connections ----
  const counts = useMemo(() => {
    const visible = allSessions.filter((s) => !s.hidden);
    return {
      total: visible.length,
      live: visible.filter((s) => !s.ended_at).length,
      ended: visible.filter((s) => !!s.ended_at).length,
      hidden: allSessions.length - visible.length,
    };
  }, [allSessions]);

  const sessions = useMemo(() => {
    let rows = allSessions;
    if (!showHidden) rows = rows.filter((s) => !s.hidden);
    if (stateF === "live") rows = rows.filter((s) => !s.ended_at);
    else if (stateF === "ended") rows = rows.filter((s) => !!s.ended_at);
    const q = clientQ.trim().toLowerCase();
    if (q) rows = rows.filter((s) => (s.client_name || "").toLowerCase().includes(q));
    return rows;
  }, [allSessions, showHidden, stateF, clientQ]);

  // ---- derived: settings by key ----
  const myBy = useMemo(() => Object.fromEntries(myRows.map((r) => [r.key, r])), [myRows]);
  const admBy = useMemo(() => Object.fromEntries(admRows.map((r) => [r.key, r])), [admRows]);

  // ---- writes (immediate commit; null resets to env default) ----
  const clearErr = (key: string) =>
    setErr((x) => {
      if (!(key in x)) return x;
      const y = { ...x };
      delete y[key];
      return y;
    });

  async function putMine(key: string, value: boolean | number | string | null, revert?: () => void) {
    try {
      const r = await api.putMySettings({ [key]: value });
      setMyRows(r.settings);
      clearErr(key);
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      revert?.();
      setErr((x) => ({ ...x, [key]: e.message || String(e) }));
    }
  }

  async function putAdmin(key: string, value: boolean | number | string | null, revert?: () => void) {
    if (!isAdmin) {
      setErr((x) => ({ ...x, [key]: "admin role required — deployment settings are read-only for you" }));
      return;
    }
    try {
      const r = await api.putAdminSettings({ [key]: value });
      setAdmRows(r.settings);
      clearErr(key);
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      revert?.();
      const msg = /403/.test(String(e.message)) ? "admin role required (users.is_admin)" : e.message || String(e);
      setErr((x) => ({ ...x, [key]: msg }));
    }
  }

  async function toggleHide(s: MCPSession) {
    try {
      await api.setSessionHidden(s.id, !s.hidden);
      const r = await api.adminSessions("?state=all&limit=100&include_hidden=true");
      setAllSessions(r.sessions);
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      setErr((x) => ({ ...x, connections: e.message || String(e) }));
    }
  }

  // P1 call log — expand/collapse the observed-message list for one connection.
  async function toggleCalls(s: MCPSession) {
    if (callLogs[s.id]) {
      setCallLogs((m) => {
        const next = { ...m };
        delete next[s.id];
        return next;
      });
      return;
    }
    if (callsBusyId === s.id) return;
    setCallsBusyId(s.id);
    try {
      const r = await api.sessionCalls(s.id, 100);
      setCallLogs((m) => ({ ...m, [s.id]: r.calls }));
      clearErr("connections");
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      setErr((x) => ({ ...x, connections: e.message || String(e) }));
    } finally {
      setCallsBusyId(null);
    }
  }

  async function issueToken() {
    try {
      const r = await api.issueToken();
      setNewToken(r.token);
      setTokens((await api.tokens()).tokens);
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      setErr((x) => ({ ...x, tokens: e.message || String(e) }));
    }
  }

  // ---- invite codes (one-time signup, admin tier) ----
  async function mintInvite() {
    try {
      const r = await api.createInvite();
      setNewInvite({ code: r.code, expires_at: r.expires_at });
      setInvites((await api.invites()).invites);
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      setErr((x) => ({ ...x, invites: e.message || String(e) }));
    }
  }

  async function revokeInviteCode(id: string) {
    try {
      await api.revokeInvite(id);
      setInvites((await api.invites()).invites);
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      const msg = /409/.test(String(e.message)) ? "already used — the audit row is kept" : e.message || String(e);
      setErr((x) => ({ ...x, invites: msg }));
    }
  }

  // ---- user-admin section (docs/mockups/admin-users/README.md) ----
  async function mintOtp(userId: string, killLiveTokens: boolean) {
    try {
      setOtpTicket(await api.createResetOtp(userId, killLiveTokens));
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      setErr((x) => ({ ...x, users: e.message || String(e) }));
    }
  }

  async function issueViewAs(userId: string) {
    try {
      setViewAsTicket(await api.createViewAs(userId));
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      setErr((x) => ({ ...x, users: e.message || String(e) }));
    }
  }

  async function openDetails(userId: string) {
    if (details[userId]) {
      setDetails((m) => {
        const n = { ...m };
        delete n[userId];
        return n;
      });
      return;
    }
    if (detailsBusy[userId]) return;
    setDetailsBusy((m) => ({ ...m, [userId]: true }));
    try {
      const [s, c] = await Promise.all([api.adminUserSettings(userId), api.adminUserCredentials(userId)]);
      setDetails((m) => ({ ...m, [userId]: { settings: s.settings, credentials: c.credentials } }));
      clearErr("users");
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      setErr((x) => ({ ...x, users: e.message || String(e) }));
    } finally {
      setDetailsBusy((m) => ({ ...m, [userId]: false }));
    }
  }

  async function revokeCred(userId: string, agentId: string) {
    if (!confirm("Revoke this agent's secret? Hosts using it stop being able to mint tokens (already-minted tokens live out their TTL).")) return;
    try {
      await api.revokeAdminUserCredential(userId, agentId);
      const [s, c] = await Promise.all([api.adminUserSettings(userId), api.adminUserCredentials(userId)]);
      setDetails((m) => ({ ...m, [userId]: { settings: s.settings, credentials: c.credentials } }));
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      const msg = /403/.test(String(e.message)) ? "not this workspace's agent — or none is active" : e.message || String(e);
      setErr((x) => ({ ...x, users: msg }));
    }
  }

  async function revokeToken(id: string) {
    try {
      await api.revokeToken(id);
      setTokens((await api.tokens()).tokens);
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      const msg = /409/.test(String(e.message)) ? "this is your last valid credential — issue a replacement first" : e.message || String(e);
      setErr((x) => ({ ...x, tokens: msg }));
    }
  }

  // chain entries for the digest-pref select (deployment-provisioned only)
  const chainEntries = useMemo(() => {
    const out: string[] = [];
    for (const part of String(admBy.digest_chain?.value || "").split(",")) {
      const p = part.trim();
      if (/^[a-z]+:.+$/i.test(p)) out.push(p);
    }
    return out;
  }, [admBy]);

  function navItem(href: string, icon: string, label: string, count?: string) {
    return (
      <Link href={href} className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-[12.5px] text-zinc-400 hover:bg-zinc-800/60 hover:text-zinc-200">
        <span className="w-4 text-center text-[13px]">{icon}</span>
        {label}
        {count && <span className="ml-auto font-mono text-[10.5px] text-zinc-600">{count}</span>}
      </Link>
    );
  }

  function navLabel(text: string, extra?: React.ReactNode) {
    return (
      <div className="mb-1 mt-4 px-2 first:mt-0">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">{text}</span>
        {extra}
      </div>
    );
  }

  return (
    <main className="w-full px-4 pb-16">
      {/* header — same user cluster as the board */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-800/80 py-4">
        <div>
          <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">
            dokkaebi / admin · console — two tiers of settings, one scroll
          </div>
          <h1 className="mt-0.5 flex items-center gap-2.5 text-lg font-bold text-zinc-100">
            Admin console
            {isAdmin ? (
              <span className="rounded-full border border-emerald-400/40 bg-emerald-400/10 px-2 py-px text-[10.5px] font-semibold text-emerald-300">
                signed in as {me?.username} · administrator
              </span>
            ) : (
              <span className="rounded-full border border-zinc-700 bg-zinc-900 px-2 py-px text-[10.5px] font-semibold text-zinc-400">
                signed in as {me?.username || "…"} · member — deployment rows read-only
              </span>
            )}
          </h1>
        </div>
        <UserCluster me={me} />
      </header>

      <div className="mt-4 flex items-start gap-6">
        {/* ── left nav (anchors, one scroll) ── */}
        <nav className="sticky top-4 hidden w-[210px] shrink-0 space-y-0.5 lg:block">
          {navLabel("console · everyone")}
          {navItem("#status", "◉", "Status", overview ? "ok" : undefined)}
          {navItem("#connections", "⇄", "Connections", `${counts.total} · ${counts.live} live`)}

          {navLabel("you · user-level")}
          {navItem("#board", "▦", "Board & display")}
          {navItem("#digest-pref", "✳", "Digest preference")}
          {navItem("#tokens", "⚿", "Your tokens", String(tokens.length))}

          {navLabel("deployment · admin")}
          {navItem("#invites", "✉", "Invite codes", isAdmin ? String(invites.length) : undefined)}
          {navItem("#users", "⚇", "Users", isAdmin ? String(users.length) : undefined)}
          {navItem("#access", "⚿", "Access & signup")}
          {navItem("#models", "✦", "Models & digests")}
          {navItem("#sessions-behavior", "⏱", "Session behavior")}
          {navItem("#storage", "▤", "Storage & limits")}

          <p className="mt-5 rounded-lg border border-dashed border-zinc-800 p-2.5 text-[11px] leading-relaxed text-zinc-600">
            Reached from the top-right — <b className="text-zinc-400">⚙ admin</b>, before “log off”. You / Deployment rows are two scopes of one{" "}
            <code className="font-mono text-[10px]">settings</code> table; saved overrides apply immediately, env stays the ops default.
          </p>
        </nav>

        {/* ── content ── */}
        <div className="min-w-0 max-w-[860px] flex-1">
          {err.general && (
            <div className="mb-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">{err.general}</div>
          )}

          <OverviewPanel overview={overview} />

          <ConnectionsPanel
            sessions={sessions}
            counts={counts}
            stateF={stateF}
            onStateChange={setStateF}
            clientQ={clientQ}
            onClientQChange={setClientQ}
            showHidden={showHidden}
            onShowHiddenChange={setShowHidden}
            callLogs={callLogs}
            callsBusyId={callsBusyId}
            onToggleCalls={toggleCalls}
            onToggleHide={toggleHide}
            error={err.connections}
          />

          <YouSettingsPanel
            myBy={myBy}
            chainEntries={chainEntries}
            admDigestChainValue={admBy.digest_chain?.value}
            putMine={putMine}
            setMyRows={setMyRows}
            err={err}
          />

          <TokensPanel tokens={tokens} newToken={newToken} onIssue={issueToken} onRevoke={revokeToken} error={err.tokens} />

          {/* ═══════ Deployment — admin-level settings ═══════ */}
          <hr className="mb-5 border-zinc-800" />
          {isAdmin && (
            <InvitesPanel invites={invites} newCode={newInvite} onMint={mintInvite} onRevoke={revokeInviteCode} error={err.invites} />
          )}
          {isAdmin && (
            <UsersPanel
              users={users}
              error={err.users}
              otpTicket={otpTicket}
              viewAsTicket={viewAsTicket}
              details={details}
              detailsBusy={detailsBusy}
              onMintOtp={mintOtp}
              onIssueViewAs={issueViewAs}
              onEnterViewAs={(tok) => enterViewAs(tok, "/")}
              onOpenDetails={openDetails}
              onRevokeCred={revokeCred}
            />
          )}
          <DeploymentSettingsPanel admBy={admBy} isAdmin={isAdmin} putAdmin={putAdmin} setAdmRows={setAdmRows} err={err} />

          <hr className="mb-4 border-zinc-800" />
          <p className="text-[11px] leading-relaxed text-zinc-600">
            Proposal B — selected 2026-11-21. Two tiers of one scoped settings table: <b className="text-zinc-400">You</b> rows (user-scoped, anyone with a token) and{" "}
            <b className="text-zinc-400">Deployment</b> rows (admin-gated via users.is_admin, 403 otherwise). Saved overrides apply immediately — the worker & MCP server re-read at decision time; env vars stay authoritative for ops. Phases P0→P2 in{" "}
            <Link href="/" className="text-sky-300/80 hover:text-sky-200">back to the board →</Link>
          </p>
        </div>
      </div>
    </main>
  );
}
