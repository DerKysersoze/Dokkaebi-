"use client";

/**
 * Shared header user cluster (docs/mockups/admin-area/README.md, decision 1):
 * username · admin chip · ⚙ admin console entry · log off — the same on every
 * page, with the Admin link sitting BEFORE "log off" as requested.
 */
import Link from "next/link";
import { setToken, Me } from "../lib/api";

export function UserCluster({ me }: { me: Me | null }) {
  return (
    <span className="flex items-center gap-3 text-xs text-zinc-400">
      <span>{me?.username || "…"}</span>
      {me?.is_admin && (
        <span
          title="administrator — may write deployment-level settings"
          className="rounded-full border border-amber-500/40 bg-amber-500/10 px-1.5 py-px text-[10px] font-medium tracking-wide text-amber-300"
        >
          admin
        </span>
      )}
      <Link
        href="/admin"
        title="Admin console — connections, status, settings, tokens"
        className="rounded-md border border-zinc-700 px-2 py-1 text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200"
      >
        ⚙ admin
      </Link>
      {me?.is_admin && (
        <Link
          href="/sql"
          title="SQL browser — tables, browse, read-only queries (admin)"
          className="rounded-md border border-zinc-700 px-2 py-1 text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200"
        >
          🗄 database
        </Link>
      )}
      <button
        onClick={() => setToken(null)}
        title="Log off this browser"
        className="rounded-md border border-zinc-700 px-2 py-1 text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200"
      >
        log off
      </button>
    </span>
  );
}
