"use client";

/**
 * App rail — the persistent 64px left navigation (nav-unification DEPLOY_PLAN
 * phase 1; mockup app-rail v3 `.rail`). The SAME rail on every screen:
 *
 *  · logo mark → board (first screen after login)
 *  · Board · Reports · Admin — active state from the pathname, 3px sky bar
 *    on the active button (mockup `.rbtn.on::before`)
 *  · grow · live dot · MCP tokens (the existing MCPPanel) · account
 *    (avatar + menu: MCP tokens · Admin console · log off)
 *
 * Real inline-SVG icons only (chrome/icons.tsx — no emoji). /sql keeps its
 * standalone chrome and the login screen renders without the rail.
 */
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { setToken, type Me } from "../../lib/api";
import { MCPPanel } from "../admin/MCPPanel";
import { Icon, type IconName } from "./icons";

const NAV: { href: string; icon: IconName; label: string; match: (p: string) => boolean }[] = [
  { href: "/", icon: "kanban", label: "Board", match: (p) => p === "/" || p.startsWith("/job") },
  // AI harness (docs/ai-harness-plan.md) — the in-product chat surface; the
  // sparkles mark is the mockup's (docs/mockups/harness), between Board and Reports.
  { href: "/harness", icon: "sparkles", label: "Harness", match: (p) => p.startsWith("/harness") },
  { href: "/reporting", icon: "reports", label: "Reports", match: (p) => p.startsWith("/reporting") },
  { href: "/admin", icon: "admin", label: "Admin", match: (p) => p.startsWith("/admin") },
];

const ITEM =
  "group relative flex h-[42px] w-[42px] items-center justify-center rounded-[11px] border transition-colors";
const ITEM_ON = "border-zinc-700 bg-zinc-800/70 text-zinc-100";
const ITEM_OFF = "border-transparent text-zinc-500 hover:bg-zinc-800/50 hover:text-zinc-200";

function Tip({ children }: { children: React.ReactNode }) {
  return (
    <span className="pointer-events-none absolute left-[54px] top-1/2 z-50 -translate-y-1/2 whitespace-nowrap rounded-md border border-zinc-600 bg-zinc-950 px-2 py-1 text-[11.5px] font-medium text-zinc-300 opacity-0 shadow-xl transition-opacity duration-100 group-hover:opacity-100">
      {children}
    </span>
  );
}

const MENU_ITEM =
  "flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-left text-[12.5px] text-zinc-300 hover:bg-zinc-800/70 hover:text-zinc-100";

export function AppRail({ me }: { me: Me | null }) {
  const pathname = usePathname() || "/";
  const [mcpOpen, setMcpOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [menuPos, setMenuPos] = useState({ top: 8, left: 72 });
  const menuRef = useRef<HTMLDivElement>(null);
  const avBtnRef = useRef<HTMLButtonElement>(null);

  // account menu: close on outside click / Escape
  useEffect(() => {
    if (!menuOpen) return;
    const onDoc = (e: MouseEvent) => {
      const t = e.target as Node;
      if (menuRef.current?.contains(t) || avBtnRef.current?.contains(t)) return;
      setMenuOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMenuOpen(false);
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [menuOpen]);

  function toggleMenu() {
    if (menuOpen) return setMenuOpen(false);
    const r = avBtnRef.current?.getBoundingClientRect();
    setMenuPos(r ? { top: Math.max(8, r.top - 4), left: 72 } : { top: 8, left: 72 });
    setMenuOpen(true);
  }

  return (
    <aside
      aria-label="Dokkaebi"
      className="sticky top-0 z-40 flex h-screen w-[64px] shrink-0 flex-col items-center gap-1.5 border-r border-zinc-800/70 bg-zinc-900/40 py-3"
    >
      {/* logo mark → board (the first screen after login) */}
      <Link
        href="/"
        title="Dokkaebi — Board"
        aria-label="Dokkaebi — Board"
        className="mb-1.5 flex h-10 w-10 items-center justify-center rounded-[11px] border border-zinc-800 bg-zinc-950 transition-colors hover:border-zinc-600"
      >
        <img src="/dokkaebi-logo.png" alt="Dokkaebi" className="h-8 w-auto" />
      </Link>

      <span className="mb-1 h-px w-[26px] bg-zinc-800" aria-hidden />

      {NAV.map((n) => {
        const on = n.match(pathname);
        return (
          <Link
            key={n.href}
            href={n.href}
            aria-label={n.label}
            aria-current={on ? "page" : undefined}
            className={`${ITEM} ${on ? ITEM_ON : ITEM_OFF}`}
          >
            {/* 3px sky bar on the rail's left edge (mockup `.rbtn.on::before`).
                Rail 64px − button 42px = 11px centering margin, so -11px lands it
                flush to the edge. Explicit px: the app's 13px root font-size scales
                rem-based offsets, which would push this off-screen. */}
            {on && <span className="absolute -left-[11px] top-3 bottom-3 w-[3px] rounded-r bg-sky-400" aria-hidden />}
            <Icon name={n.icon} size={20} />
            <Tip>{n.label}</Tip>
          </Link>
        );
      })}

      <span className="flex-1" aria-hidden />

      {/* live — updates stream in over the socket */}
      <span
        className="flex h-[22px] w-[30px] items-center justify-center"
        title="Live — updates stream in over the socket"
      >
        <span className="h-[7px] w-[7px] animate-pulse rounded-full bg-emerald-400" />
      </span>

      {/* MCP tokens — the existing panel (docs/auth-redesign-plan.md §5.5) */}
      <button
        onClick={() => setMcpOpen(true)}
        aria-label="MCP tokens"
        className={`${ITEM} ${mcpOpen ? ITEM_ON : ITEM_OFF}`}
      >
        <Icon name="mcp" size={18} />
        <Tip>MCP tokens</Tip>
      </button>

      {/* account — avatar + menu (admin · log off) */}
      <button
        ref={avBtnRef}
        onClick={toggleMenu}
        aria-label={`${me?.username || "account"} — menu`}
        aria-expanded={menuOpen}
        className={`${ITEM} ${menuOpen ? ITEM_ON : ITEM_OFF}`}
      >
        <span className="flex h-7 w-7 items-center justify-center rounded-full border border-zinc-600 bg-gradient-to-br from-zinc-600 to-zinc-800 text-[11px] font-bold text-zinc-200">
          {(me?.username || "•").slice(0, 1).toUpperCase()}
        </span>
        <Tip>{me?.username || "Account"} — menu</Tip>
      </button>

      {menuOpen && (
        <div
          ref={menuRef}
          role="menu"
          style={menuPos}
          className="fixed z-50 w-[230px] rounded-[10px] border border-zinc-700 bg-zinc-950 p-1.5 shadow-2xl"
        >
          <div className="mb-1 border-b border-zinc-800/70 px-2.5 pb-1.5 pt-1.5">
            <div className="truncate text-[12.5px] font-semibold text-zinc-100">{me?.username || "…"}</div>
            <div className="text-[11px] text-zinc-500">
              {me?.is_admin ? "administrator" : "member"} · this workspace
            </div>
          </div>
          <button role="menuitem" className={MENU_ITEM} onClick={() => { setMenuOpen(false); setMcpOpen(true); }}>
            <Icon name="mcp" size={15} className="shrink-0 text-zinc-500" />
            MCP tokens
          </button>
          <Link role="menuitem" href="/admin" className={MENU_ITEM} onClick={() => setMenuOpen(false)}>
            <Icon name="admin" size={15} className="shrink-0 text-zinc-500" />
            Admin console
          </Link>
          <div className="my-1 h-px bg-zinc-800/70" aria-hidden />
          <button role="menuitem" className={`${MENU_ITEM} text-rose-400 hover:text-rose-300`} onClick={() => setToken(null)}>
            <Icon name="logout" size={15} className="shrink-0 text-rose-400/70" />
            Log off
          </button>
        </div>
      )}

      {mcpOpen && <MCPPanel me={me} onClose={() => setMcpOpen(false)} />}
    </aside>
  );
}
