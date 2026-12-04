"use client";

/**
 * /sql — database browser (phpMyAdmin-style, read-only, basics).
 *
 * Layout: left table rail (name + row count) · right mode panel —
 *   Browse: selected table's columns + rows with pagination
 *   Query:  one validated SELECT + clickable example queries
 *
 * Admin-gated: the console sees the WHOLE database across workspaces, so it
 * requires users.is_admin (403 + a friendly panel otherwise). Standalone
 * surface — no folder rail (AppShell).
 */

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, token, Me, SqlTable, SqlTableDetail } from "../../lib/api";
import { useShell } from "../../components/AppShell";
import { UserCluster } from "../../components/UserCluster";
import { TablesPanel } from "../../components/sql/TablesPanel";
import { BrowsePanel } from "../../components/sql/BrowsePanel";
import { QueryPanel } from "../../components/sql/QueryPanel";
import { Icon } from "../../components/chrome/icons";

type Mode = "browse" | "query";

function ForbiddenPanel() {
  return (
    <div className="mx-auto mt-20 max-w-md rounded-xl border border-amber-500/30 bg-amber-500/5 p-6 text-center">
      <div className="flex justify-center text-zinc-500"><Icon name="lock" size={28} /></div>
      <h2 className="mt-2 text-sm font-semibold text-zinc-200">admin role required</h2>
      <p className="mt-1.5 text-xs leading-relaxed text-zinc-500">
        The SQL browser sees the whole database across workspaces, so it is limited to the admin tier
        (<code className="font-mono text-[10.5px]">users.is_admin</code>).
      </p>
      <Link
        href="/"
        className="mt-4 inline-block rounded-md border border-zinc-700 px-3 py-1.5 text-xs text-zinc-300 transition-colors hover:border-zinc-500"
      >
        ← back to the board
      </Link>
    </div>
  );
}

export default function SqlBrowser() {
  const { me: shellMe } = useShell();
  const [me, setMe] = useState<Me | null>(shellMe);
  const [tables, setTables] = useState<SqlTable[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<SqlTableDetail | null>(null);
  const [mode, setMode] = useState<Mode>("browse");
  const [limit, setLimit] = useState(50);
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [forbidden, setForbidden] = useState(false);

  const fail = (e: any) => {
    if (e.auth) {
      location.href = "/";
      return;
    }
    if (/^403/.test(e.message)) setForbidden(true);
    else setErr(e.message || String(e));
  };

  const loadTables = useCallback(async () => {
    setBusy(true);
    setErr("");
    try {
      // me from the API (fresh is_admin flag) + the table list in one round
      const [m, r] = await Promise.all([api.me(), api.sqlTables()]);
      setMe(m);
      setTables(r.tables);
    } catch (e: any) {
      fail(e);
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (!token()) location.href = "/"; // the board owns the login screen
    loadTables();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadTables]);

  async function loadDetail(name: string, lim: number, off: number) {
    setBusy(true);
    setErr("");
    try {
      setDetail(await api.sqlTable(name, lim, off));
    } catch (e: any) {
      setDetail(null);
      fail(e);
    } finally {
      setBusy(false);
    }
  }

  function selectTable(name: string) {
    setSelected(name);
    setMode("browse");
    setOffset(0);
    loadDetail(name, limit, 0);
  }

  function page(delta: number) {
    if (!selected) return;
    const next = Math.max(0, offset + delta * limit);
    setOffset(next);
    loadDetail(selected, limit, next);
  }

  function changeLimit(l: number) {
    setLimit(l);
    setOffset(0);
    if (selected) loadDetail(selected, l, 0);
  }

  function modeTab(m: Mode, label: string) {
    return (
      <button
        onClick={() => {
          setMode(m);
          if (m === "browse" && selected && !detail) loadDetail(selected, limit, offset);
        }}
        className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
          mode === m
            ? "bg-sky-400/10 text-sky-200 ring-1 ring-inset ring-sky-400/30"
            : "text-zinc-400 hover:bg-zinc-800/60 hover:text-zinc-200"
        }`}
      >
        {label}
      </button>
    );
  }

  return (
    <main className="w-full px-4 pb-16">
      {/* header — same user cluster as the board */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-800/80 py-4">
        <div>
          <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">
            dokkaebi / sql · database browser — read-only, admin tier
          </div>
          <h1 className="mt-0.5 flex items-center gap-2.5 text-lg font-bold text-zinc-100">
            <span className="inline-flex items-center gap-2"><Icon name="database" size={16} /> Database</span>
            <span className="rounded-full border border-zinc-700 bg-zinc-900 px-2 py-px text-[10.5px] font-semibold text-zinc-400">
              SELECT-only · rows capped at 500
            </span>
          </h1>
        </div>
        <UserCluster me={me} />
      </header>

      {forbidden ? (
        <ForbiddenPanel />
      ) : (
        <div className="mt-4 flex items-start gap-5">
          {/* left rail — the tables */}
          <aside className="w-[230px] shrink-0">
            <TablesPanel
              tables={tables}
              selected={selected}
              busy={busy}
              onSelect={selectTable}
              onRefresh={loadTables}
            />
          </aside>

          {/* main panel — browse or query */}
          <div className="min-w-0 flex-1">
            <div className="mb-4 flex items-center gap-1.5">
              {modeTab("browse", "Browse table")}
              {modeTab("query", "Query console")}
              <Link
                href="/"
                className="ml-auto text-[11px] text-zinc-600 transition-colors hover:text-zinc-400"
              >
                back to the board →
              </Link>
            </div>

            {mode === "browse" ? (
              <BrowsePanel
                detail={detail}
                busy={busy}
                err={err}
                limit={limit}
                onPrev={() => page(-1)}
                onNext={() => page(1)}
                onLimit={changeLimit}
              />
            ) : (
              <QueryPanel />
            )}
          </div>
        </div>
      )}
    </main>
  );
}
