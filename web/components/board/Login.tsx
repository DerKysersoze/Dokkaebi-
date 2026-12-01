"use client";

/**
 * Auth screen — invite-code flow (docs/mockups/invite-codes/README.md).
 *
 *  · Sign in       username + password → session token (tokens COEXIST — a second
 *                  login never 409s and never kills MCP clients; plan §4.2)
 *  · Create account username + password + one-time invite code (minted by an admin;
 *                  the code is discarded on use — plan §5.3)
 *  · Change password  forced when login 403s with "password change required"
 *                     (bootstrapped admin/admin until first change — no token is issued before it)
 *  · Reset password admin-minted one-time code in the password field + new password
 *                     (docs/mockups/admin-users/README.md — same redemption shape as change)
 *  · Paste token   unchanged ops path for existing dkb_ credentials (session tokens only —
 *                  MCP tokens are MCP-surface-only and 403 on REST, plan §8.1)
 *
 * Password requirement hints come from the public deployment policy
 * (GET /api/v1/password-policy — plan §5.4; default min 8, no class requirements).
 */
import { useEffect, useState } from "react";
import { api, setToken, PasswordPolicy } from "../../lib/api";

/** "min 8 chars" or "min 10 chars (digit, symbol)" — from the live policy. */
function pwHint(p: PasswordPolicy | null): string {
  if (!p) return "min 8 chars";
  const classes = [
    p.require_upper && "uppercase",
    p.require_digit && "digit",
    p.require_symbol && "symbol",
  ].filter(Boolean) as string[];
  return `min ${p.min_length} chars` + (classes.length ? ` (${classes.join(", ")})` : "");
}

type Mode = "signin" | "register" | "change" | "reset";

export function Login() {
  const [mode, setMode] = useState<Mode>("signin");
  const [u, setU] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState(""); // new password (register / change / reset)
  const [code, setCode] = useState("");
  const [t, setT] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [hint, setHint] = useState("");
  const [policy, setPolicy] = useState<PasswordPolicy | null>(null);

  // Deployment password policy (public, pre-auth — plan §5.4): drives every
  // "min N chars" hint on this screen. Falls back to the default (min 8).
  useEffect(() => {
    api.passwordPolicy().then((r) => setPolicy(r.policy)).catch(() => {});
  }, []);

  function switchMode(m: Mode) {
    setMode(m);
    setErr("");
    setHint("");
  }

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setErr("");
    setHint("");
    try {
      await fn();
    } catch (e: any) {
      const msg = String(e.message || e);
      // Forced password change (bootstrapped admin) — no token was issued;
      // route straight into the change form with the username pre-filled.
      if (mode === "signin" && msg.includes("password change required")) {
        setMode("change");
        setHint(`This account still has its default password. Set a new one (${pwHint(policy)}) to continue — no token is issued until you do.`);
      } else {
        setErr(msg.replace(/^[0-9]{3}\s*<\/?detail>?\s*/i, "").replace(/^{"detail":"|"}$/g, ""));
      }
      setBusy(false);
    }
  }

  async function submitSignin() {
    await run(async () => {
      if (t.trim()) {
        setToken(t.trim()); // ops path — existing raw credential
        return;
      }
      const r = await api.login(u.trim().toLowerCase(), pw);
      setToken(r.token);
    });
  }

  async function submitRegister() {
    await run(async () => {
      const r = await api.register(u.trim().toLowerCase(), pw2, code.trim());
      setToken(r.token);
    });
  }

  async function submitChange() {
    await run(async () => {
      await api.changePassword(u.trim().toLowerCase(), pw, pw2);
      // Now the normal login — issues a fresh session token (tokens coexist;
      // the one-live-token rule is gone, docs/auth-redesign-plan.md §4.2).
      const r = await api.login(u.trim().toLowerCase(), pw2);
      setToken(r.token);
    });
  }

  async function submitReset() {
    await run(async () => {
      // Redeem the one-time code (code goes in the password field), then the
      // normal login — same shape as the forced-change flow above.
      await api.resetPassword(u.trim().toLowerCase(), code.trim(), pw2);
      const r = await api.login(u.trim().toLowerCase(), pw2);
      setToken(r.token);
    });
  }

  function enterReset() {
    switchMode("reset");
    setHint(
      `An administrator issued a one-time reset code for you. Enter it below with a new password (${pwHint(policy)}). ` +
        "The code works exactly once and expires after 30 minutes.",
    );
  }

  const submit =
    mode === "signin" ? submitSignin : mode === "register" ? submitRegister : mode === "reset" ? submitReset : submitChange;

  const inputCls = "w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm outline-none focus:border-zinc-500";
  const labelCls = "text-[11px] uppercase tracking-wider text-zinc-500";

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-xl flex-col items-center justify-center px-4">
      <div className="mb-6 flex justify-center">
        <img src="/dokkaebi-logo.png" alt="DOKKAEBI — agentic work observatory" className="h-[256px] w-[256px]" />
      </div>
      <div className="w-full max-w-sm space-y-3 rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
        {/* mode tabs */}
        <div className="flex gap-1 rounded-lg bg-zinc-950 p-1 text-xs font-medium">
          {(["signin", "register"] as Mode[]).map((m) => (
            <button
              key={m}
              onClick={() => switchMode(m)}
              className={`flex-1 rounded-md px-2 py-1.5 transition-colors ${
                mode === m ? "bg-zinc-800 text-zinc-100" : "text-zinc-500 hover:text-zinc-300"
              }`}
            >
              {m === "signin" ? "Sign in" : "Create account"}
            </button>
          ))}
        </div>

        {hint && (
          <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs leading-relaxed text-amber-200">{hint}</div>
        )}

        {mode === "signin" && (
          <div className="space-y-3">
            <div>
              <div className={labelCls}>Workspace</div>
              <input value={u} onChange={(e) => setU(e.target.value)} onKeyDown={(e) => e.key === "Enter" && submit()} placeholder="username" className={inputCls} />
            </div>
            <div>
              <div className={labelCls}>Password</div>
              <input
                type="password"
                value={pw}
                onChange={(e) => setPw(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && submit()}
                placeholder="••••••••"
                className={inputCls}
              />
            </div>
            <input value={t} onChange={(e) => setT(e.target.value)} placeholder="…or paste an existing dkb_ token" className={inputCls} />
            <button type="button" onClick={enterReset} className="text-left text-[11px] text-zinc-500 underline decoration-zinc-700 underline-offset-2 hover:text-zinc-300">
              Forgot your password? Reset with an admin code
            </button>
          </div>
        )}

        {mode === "register" && (
          <div className="space-y-3">
            <div>
              <div className={labelCls}>New username</div>
              <input
                value={u}
                onChange={(e) => setU(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && submit()}
                placeholder="yourname"
                className={inputCls}
              />
            </div>
            <div>
              <div className={labelCls}>Password ({pwHint(policy)})</div>
              <input
                type="password"
                value={pw2}
                onChange={(e) => setPw2(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && submit()}
                placeholder="••••••••"
                className={inputCls}
              />
            </div>
            <div>
              <div className={labelCls}>Invite code</div>
              <input
                value={code}
                onChange={(e) => setCode(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && submit()}
                placeholder="DOK-…-…-…-…"
                className={`${inputCls} font-mono tracking-wide`}
              />
              <p className="mt-1 text-[11px] leading-relaxed text-zinc-600">
                One-time, expires after 7 days. An administrator mints it in the Admin console → Invite codes.
              </p>
            </div>
          </div>
        )}

        {mode === "change" && (
          <div className="space-y-3">
            <div>
              <div className={labelCls}>Username</div>
              <input value={u} onChange={(e) => setU(e.target.value)} className={inputCls} />
            </div>
            <div>
              <div className={labelCls}>Current password</div>
              <input type="password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="••••••••" className={inputCls} />
            </div>
            <div>
              <div className={labelCls}>New password ({pwHint(policy)})</div>
              <input
                type="password"
                value={pw2}
                onChange={(e) => setPw2(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && submit()}
                placeholder="••••••••"
                className={inputCls}
              />
            </div>
          </div>
        )}

        {mode === "reset" && (
          <div className="space-y-3">
            <div>
              <div className={labelCls}>Username</div>
              <input value={u} onChange={(e) => setU(e.target.value)} className={inputCls} />
            </div>
            <div>
              <div className={labelCls}>Reset code — in the password field</div>
              <input
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="RST-…-…"
                className={`${inputCls} font-mono tracking-wide`}
              />
              <p className="mt-1 text-[11px] leading-relaxed text-zinc-600">
                One-time, issued by an administrator (Admin console → Users → reset password). Valid for 30 minutes.
              </p>
            </div>
            <div>
              <div className={labelCls}>New password ({pwHint(policy)})</div>
              <input
                type="password"
                value={pw2}
                onChange={(e) => setPw2(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && submit()}
                placeholder="••••••••"
                className={inputCls}
              />
            </div>
            <button type="button" onClick={() => switchMode("signin")} className="text-left text-[11px] text-zinc-500 underline decoration-zinc-700 underline-offset-2 hover:text-zinc-300">
              ← back to sign in
            </button>
          </div>
        )}

        {err && <div className="text-xs leading-relaxed text-rose-400">{err}</div>}

        <button
          onClick={submit}
          disabled={busy || (mode === "signin" ? !u.trim() && !t.trim() : mode === "register" ? !(u.trim() && pw2 && code.trim()) : mode === "reset" ? !(u.trim() && code.trim() && pw2) : !(u.trim() && pw && pw2))}
          className="w-full rounded-lg bg-zinc-100 py-2 text-sm font-medium text-zinc-950 hover:bg-white disabled:opacity-40"
        >
          {busy ? "…" : mode === "signin" ? "Enter" : mode === "register" ? "Create workspace" : mode === "reset" ? "Set new password & enter" : "Set password & enter"}
        </button>

        <p className="text-xs leading-5 text-zinc-500">
          Each user has their own workspace: the agents you register (Claude, OpenAI, local) report here, and every action
          is attributed to your agents.
        </p>
      </div>
    </main>
  );
}
