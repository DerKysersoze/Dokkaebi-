"use client";

/**
 * /admin — route console (Proposal B, selected 2026-11-21).
 * docs/mockups/admin-area/README.md · mockup: proposal-b-route.html
 *
 * One scroll, left nav anchors:
 *   Console · everyone      Status · Connections (the home of MCP sessions)
 *   You · user-level        Board & display · Digest preference
 *   Deployment · admin      Access & signup (incl. password policy) · Models &
 *                           digests · Session behavior · Storage & limits
 *                           (writes 403 without users.is_admin; values stay
 *                           readable — env stays the ops default)
 *
 * MCP tokens live in the top-right "MCP" button (UserCluster → MCPPanel,
 * docs/auth-redesign-plan.md §5.5) — the old "Your tokens" section and the
 * TTL settings were removed with the rotation machinery (plan §5.6).
 *
 * Sections live in web/components/admin/*.tsx — this file is the container:
 * state, derived data, writes, and the page shell (header / nav / footer).
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { api, token, enterViewAs, Me, MCPSession, MCPSessionCall, Overview, SettingRow, InviteCodeView, AdminUserView, ResetOtpTicket, ViewAsTicket, SkillRuleView } from "../../lib/api";
import { useShell } from "../../components/AppShell";
import { SurfaceBar } from "../../components/chrome/SurfaceBar";
import { Icon, type IconName } from "../../components/chrome/icons";
import { OverviewPanel } from "../../components/admin/OverviewPanel";
import { ConnectionsPanel } from "../../components/admin/ConnectionsPanel";
import { YouSettingsPanel } from "../../components/admin/YouSettingsPanel";
import { InvitesPanel } from "../../components/admin/InvitesPanel";
import { UsersPanel, UserDetails } from "../../components/admin/UsersPanel";
import { DeploymentSettingsPanel } from "../../components/admin/DeploymentSettingsPanel";
import { SkillRulesPanel } from "../../components/admin/SkillRulesPanel";
import { ReportingTemplatePanel } from "../../components/admin/ReportingTemplatePanel";

export default function AdminConsole() {
  const { me: shellMe } = useShell();
  const [me, setMe] = useState<Me | null>(shellMe);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [allSessions, setAllSessions] = useState<MCPSession[]>([]);
  const [myRows, setMyRows] = useState<SettingRow[]>([]);
  const [admRows, setAdmRows] = useState<SettingRow[]>([]);
  // Invite codes (admin tier only — 403 for members; docs/mockups/invite-codes/README.md)
  const [invites, setInvites] = useState<InviteCodeView[]>([]);
  const [newInvite, setNewInvite] = useState<{ code: string; expires_at: string } | null>(null);
  // User-admin section (admin tier; docs/mockups/admin-users/README.md)
  const [users, setUsers] = useState<AdminUserView[]>([]);
  const [otpTicket, setOtpTicket] = useState<ResetOtpTicket | null>(null);
  const [viewAsTicket, setViewAsTicket] = useState<ViewAsTicket | null>(null);
  const [details, setDetails] = useState<Record<string, UserDetails>>({});
  const [detailsBusy, setDetailsBusy] = useState<Record<string, boolean>>({});
  // Skill rules (docs/skill-serving-plan.md) — readable by every workspace,
  // writes admin tier; the panel owns its own writes/history.
  const [skillRule, setSkillRule] = useState<SkillRuleView | null>(null);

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
      const [m, ov, sess, my, adm] = await Promise.all([
        api.me(),
        api.overview(),
        api.adminSessions("?state=all&limit=100&include_hidden=true"),
        api.mySettings(),
        api.adminSettings(),
      ]);
      setMe(m);
      setOverview(ov);
      setAllSessions(sess.sessions);
      setMyRows(my.settings);
      setAdmRows(adm.settings);
      try {
        setSkillRule(await api.skillRules());
      } catch (e: any) {
        if (e.auth) { location.href = "/"; return; }
        setErr((x) => ({ ...x, "skill-rules": e.message || String(e) }));
      }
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

  async function putAdmin(
    key: string,
    value: boolean | number | string | Record<string, boolean | number> | null,
    revert?: () => void,
  ) {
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
      // Used codes are DISCARDED on claim (docs/auth-redesign-plan.md §5.3) —
      // the row is gone, so an already-used code 404s. Expired codes are
      // purged by the listing (self-cleaning panel).
      const msg = /404/.test(String(e.message)) ? "code not found — used codes are discarded on use; expired ones are purged" : e.message || String(e);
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
      const [s, c, rv] = await Promise.all([
        api.adminUserSettings(userId),
        api.adminUserCredentials(userId),
        api.adminTokenRevocations(userId),
      ]);
      setDetails((m) => ({ ...m, [userId]: { settings: s.settings, credentials: c.credentials, revocations: rv.revocations } }));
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
      setDetails((m) => ({ ...m, [userId]: { settings: s.settings, credentials: c.credentials, revocations: m[userId]?.revocations ?? [] } }));
    } catch (e: any) {
      if (e.auth) { location.href = "/"; return; }
      const msg = /403/.test(String(e.message)) ? "not this workspace's agent — or none is active" : e.message || String(e);
      setErr((x) => ({ ...x, users: msg }));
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

  function navItem(href: string, icon: IconName, label: string, count?: string) {
    return (
      <Link href={href} className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-[12.5px] text-zinc-400 hover:bg-zinc-800/60 hover:text-zinc-200">
        <Icon name={icon} size={15} className="shrink-0 text-zinc-500" />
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
    <div className="w-full">
      {/* Unified surface bar (nav-unification phase 1) — Board · Reports · Admin
          + MCP tokens + log off live on the app rail. */}
      <SurfaceBar
        title="Admin"
        right={
          isAdmin ? (
            <span className="rounded-full border border-emerald-400/40 bg-emerald-400/10 px-2.5 py-1 text-[10.5px] font-semibold text-emerald-300">
              {me?.username || "…"} · administrator
            </span>
          ) : (
            <span className="rounded-full border border-zinc-700 bg-zinc-900 px-2.5 py-1 text-[10.5px] font-semibold text-zinc-400">
              {me?.username || "…"} · member — deployment rows read-only
            </span>
          )
        }
      />

      <main className="w-full px-4 pb-16">
      <div className="mt-4 flex items-start gap-6">
        {/* ── left nav (anchors, one scroll — sticky below the surface bar) ── */}
        <nav className="sticky top-16 hidden w-[210px] shrink-0 space-y-0.5 lg:block">
          {navLabel("console · everyone")}
          {navItem("#status", "activity", "Status", overview ? "ok" : undefined)}
          {navItem("#connections", "wifi", "Connections", `${counts.total} · ${counts.live} live`)}

          {navLabel("you · user-level")}
          {navItem("#board", "kanban", "Board & display")}
          {navItem("#digest-pref", "sparkles", "Digest preference")}

          {navLabel("deployment · admin")}
          {navItem("#invites", "mail", "Invite codes", isAdmin ? String(invites.length) : undefined)}
          {navItem("#users", "users", "Users", isAdmin ? String(users.length) : undefined)}
          {navItem("#skill-rules", "shield", "Skill rules")}
          {navItem("#access", "key", "Access & signup")}
          {navItem("#models", "sliders", "Models & digests")}
          {navItem("#sessions-behavior", "clock", "Session behavior")}
          {navItem("#storage", "database", "Storage & limits")}

          <p className="mt-5 rounded-lg border border-dashed border-zinc-800 p-2.5 text-[11px] leading-relaxed text-zinc-600">
            Reached from the app rail — <b className="text-zinc-400">Admin</b>. You / Deployment rows are two scopes of one{" "}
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

          {/* MCP tokens live in the top-right "MCP" button (UserCluster → MCPPanel,
              docs/auth-redesign-plan.md §5.5) — the old panel is gone. */}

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

          {/* Skill rules — the server-served protocol MD (docs/skill-serving-plan.md):
              its own area under admin; readable by all, writes admin tier. */}
          <SkillRulesPanel
            isAdmin={isAdmin}
            rule={skillRule}
            setRule={setSkillRule}
            err={err}
            setErr={setErr}
          />

          {/* Reporting template (custom MD) — the phase-4 stub (decision 5:
              wired, disabled): its own area, shared with the skill-sets section. */}
          <ReportingTemplatePanel isAdmin={isAdmin} />

          <DeploymentSettingsPanel admBy={admBy} isAdmin={isAdmin} putAdmin={putAdmin} setAdmRows={setAdmRows} err={err} />

          <hr className="mb-4 border-zinc-800" />
          <p className="text-[11px] leading-relaxed text-zinc-600">
            Two tiers of one scoped settings table: <b className="text-zinc-400">You</b> rows (user-scoped, anyone with a token) and{" "}
            <b className="text-zinc-400">Deployment</b> rows (admin-gated, 403 otherwise). Saved overrides apply immediately — the worker & MCP server re-read at decision time; env vars stay authoritative for ops.{" "}
            <Link href="/" className="text-sky-300/80 hover:text-sky-200">back to the board →</Link>
          </p>
        </div>
      </div>
      </main>
    </div>
  );
}
