"use client";

/**
 * App shell — the left rail (containers of all work, docs/project-folders.md)
 * is ALWAYS visible on every page: board AND job detail. Selecting a folder or
 * a card never loses the tree; picking another folder from any page returns to
 * the board filtered to it. The shell also owns the shared data (jobs ·
 * sessions · folders · me) and the single live socket, so pages just read it.
 */

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api, token, exitViewAs, Folder, Job, MCPSession, Me, ProjectListItem } from "../lib/api";
import { loadSwarm, saveSwarm, type SwarmView as SwarmMode } from "../lib/swarm";
import { applyTheme, previewTheme, themeFromSetting } from "../lib/theme";
import { useLive } from "./ui";
import { Sidebar } from "./Sidebar";
import { AppRail } from "./chrome/AppRail";
import { Icon } from "./chrome/icons";

type Shell = {
  me: Me | null;
  jobs: Job[];
  sessions: MCPSession[];
  folders: Folder[];
  projects: ProjectListItem[]; // Project-Swarm metadata (docs/project-swarm.md) — incl. 0-job projects
  folderF: string; // "all" | folder name — the applied filter, defaults to everything
  selected: string | null; // last item actually clicked in the rail (null until then)
  setFolderF: (name: string) => void;
  view: SwarmMode; // grid (default) | board surface preference (lifted here: it drives rail visibility)
  setView: (v: SwarmMode) => void;
  refresh: () => Promise<void>;
  err: string;
  ready: boolean;
};

const Ctx = createContext<Shell | null>(null);

export function useShell(): Shell {
  const s = useContext(Ctx);
  if (!s) throw new Error("useShell must be used inside <AppShell>");
  return s;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname() || "/";
  // Standalone surfaces — no folder rail: the Admin console (Proposal B),
  // the SQL browser (/sql, phpMyAdmin-style table/query tool), and the harness
  // (/harness — its chat rail carries its own projects group, so the containers
  // nav menu is redundant there; the SurfaceBar spans over to the AppRail).
  const isStandalone =
    pathname.startsWith("/admin") || pathname.startsWith("/sql") || pathname.startsWith("/harness");
  // The grid surface is full-bleed: its own unsorted tray replaces the
  // containers rail, so the rail is hidden on the board page in that mode.
  // grid is the default surface (deployment decision 1, 2026-11-30).
  const [view, setViewState] = useState<SwarmMode>("grid");
  useEffect(() => {
    const s = loadSwarm(); // saved pref applied after mount (hydration-safe)
    if (s.view) setViewState(s.view);
  }, []);
  const setView = useCallback((v: SwarmMode) => {
    setViewState(v);
    saveSwarm({ view: v });
  }, []);
  const fullBleed = pathname === "/" && view === "grid";
  const [me, setMe] = useState<Me | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [sessions, setSessions] = useState<MCPSession[]>([]);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [projects, setProjects] = useState<ProjectListItem[]>([]);
  const [folderF, setFolderFState] = useState("all");
  const [selected, setSelected] = useState<string | null>(null); // no highlight until the user picks something
  const [err, setErr] = useState("");
  const [ready, setReady] = useState(false);

  const load = useCallback(async () => {
    if (!token()) return; // logged out → login screen renders as plain children
    try {
      const [j, m, f, pr] = await Promise.all([api.jobs(), api.me(), api.folders(), api.listProjects()]);
      setJobs(j.jobs);
      setMe(m);
      setFolders(f.folders);
      setProjects(pr.projects);
      setErr("");
    } catch (e: any) {
      if (!e.auth) setErr(e.message || String(e)); // dead-token bounce is the pages' job
    }
    try {
      setSessions((await api.sessions()).sessions); // display-only; never block on it
    } catch {
      /* sessions are a nicety — the rail works without them */
    }
    setReady(true);
  }, []);

  useEffect(() => {
    load();
  }, [load]);
  // Theme (DEPLOY_PLAN phase 0, D2 per-server): the per-user `app_theme`
  // setting applied after mount (hydration-safe — no attribute in the SSR
  // HTML); `?theme=` previews without persisting. No setting → dark stands.
  useEffect(() => {
    const preview = previewTheme();
    if (preview) {
      applyTheme(preview);
      return;
    }
    if (!token()) return;
    api
      .mySettings()
      .then((r) => applyTheme(themeFromSetting(r.settings.find((s) => s.key === "app_theme")?.value)))
      .catch(() => {}); // dead token / offline — the dark default stands
  }, []);
  useLive(load, ready && !!token()); // one socket for the whole app

  const setFolderF = useCallback(
    (name: string) => {
      setFolderFState(name);
      setSelected(name); // the highlight follows the last selected item — never the default
      // Picking a folder from a job page returns to its board; on /reporting the
      // rail row IS the selection control (mockup parity: folderSelect scopes the
      // feed in place), so stay put there instead of navigating away.
      if (pathname !== "/" && pathname !== "/reporting") router.push("/");
    },
    [pathname, router],
  );

  // Hydration-safe auth branch: server + first client paint render the SAME
  // placeholder (localStorage is client-only, so token() differs across the
  // boundary). After mount we branch for real — no React #418 mismatch, no
  // login-flash on authenticated loads.
  const [client, setClient] = useState(false);
  useEffect(() => setClient(true), []);

  // The shell owns the SurfaceBar slot (nav-unification phase 2): a
  // full-width sticky row right of the app rail. Pages portal their SurfaceBar
  // into it, so the bar spans rail→window edge on EVERY surface — including
  // the ones that also show the 264px containers rail (board-kanban,
  // /reporting). The row's height is published as --surfacebar-h so the
  // containers rail and full-height page roots reserve exactly that much
  // space; 0px when the slot is empty (login screen, bar-less surfaces).
  const [slotEl, setSlotEl] = useState<HTMLDivElement | null>(null);
  useEffect(() => {
    const root = document.documentElement;
    if (!slotEl) {
      root.style.removeProperty("--surfacebar-h");
      return;
    }
    const publish = () => root.style.setProperty("--surfacebar-h", `${slotEl.getBoundingClientRect().height}px`);
    publish();
    const ro = new ResizeObserver(publish);
    ro.observe(slotEl);
    return () => ro.disconnect();
  }, [slotEl]);

  return (
    <Ctx.Provider
      value={{ me, jobs, sessions, folders, projects, folderF, selected, setFolderF, view, setView, refresh: load, err, ready }}
    >
      {!client ? (
        <div className="flex min-h-screen items-center justify-center bg-zinc-950 text-xs tracking-wide text-zinc-600">loading…</div>
      ) : token() ? (
        <div className="flex min-h-screen w-full flex-col">
          {/* View-as banner (docs/mockups/admin-users/README.md) — visible on
              EVERY page while the session is the target's read-only view-as. */}
          {me?.viewing_as && (
            <div className="sticky top-0 z-50 flex flex-wrap items-center justify-center gap-x-3 gap-y-1 border-b border-amber-400/50 bg-amber-950/85 px-4 py-2 backdrop-blur">
              <span className="flex items-center gap-1.5 text-[12px] font-semibold text-amber-200">
                <Icon name="user" size={13} /> You&rsquo;re viewing as &ldquo;{me.username}&rdquo; — read-only mode. Every write is refused (403).
              </span>
              <button
                onClick={() => exitViewAs()}
                className="rounded-md border border-amber-400/60 px-2 py-0.5 text-[11px] font-semibold text-amber-100 transition-colors hover:bg-amber-400/20"
              >
                Exit view-as
              </button>
            </div>
          )}
          <div className="flex min-h-0 flex-1">
            {/* App rail — the persistent left nav (nav-unification phase 1,
                mockup app-rail v3). /sql keeps its standalone chrome (out of
                scope); the login screen renders without the rail. */}
            {!pathname.startsWith("/sql") && <AppRail me={me} />}
            {/* Right column — the shell-owned full-width SurfaceBar slot row
                (sticky, spans rail→window edge on every surface), with the
                containers rail | page-content row parked below it. */}
            <div className="flex min-h-0 min-w-0 flex-1 flex-col">
              <div id="surface-bar-slot" ref={setSlotEl} className="sticky top-0 z-30 w-full" />
              <div className="flex min-h-0 flex-1">
                {!isStandalone && !fullBleed && (
                  <Sidebar
                    folders={folders}
                    jobs={jobs}
                    sessions={sessions}
                    selected={selected}
                    onFolder={setFolderF}
                    refresh={load}
                  />
                )}
                <div className="min-w-0 flex-1">{children}</div>
              </div>
            </div>
          </div>
        </div>
      ) : (
        children // login screen — no rail to show yet
      )}
    </Ctx.Provider>
  );
}
