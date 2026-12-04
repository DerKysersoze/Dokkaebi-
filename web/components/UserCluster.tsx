"use client";

/**
 * Shared header user cluster (docs/mockups/admin-area/README.md, decision 1):
 * username · admin chip · ⚙ admin console entry · MCP · log off — the same on
 * every page. The MCP button (docs/auth-redesign-plan.md §5.5, requirement 4)
 * sits between the admin links and "log off" and opens the MCP tokens modal
 * (generate / reveal / revoke — plus the view-as on-behalf mode).
 */
import Link from "next/link";
import { useState } from "react";
import { setToken, Me } from "../lib/api";
import { MCPPanel } from "./admin/MCPPanel";
import { Icon } from "./chrome/icons";

export function UserCluster({ me }: { me: Me | null }) {
  const [mcpOpen, setMcpOpen] = useState(false);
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
        href="/reporting"
        title="Reporting area — per-project AI-summary reports, delegated to your MCP agent"
        className="rounded-md border border-zinc-700 px-2 py-1 text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200"
      >
        <span className="flex items-center gap-1.5"><Icon name="reports" size={12} /> reporting</span>
      </Link>
      <Link
        href="/admin"
        title="Admin console — connections, status, settings"
        className="rounded-md border border-zinc-700 px-2 py-1 text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200"
      >
        <span className="flex items-center gap-1.5"><Icon name="admin" size={12} /> admin</span>
      </Link>
      {me?.is_admin && (
        <Link
          href="/sql"
          title="SQL browser — tables, browse, read-only queries (admin)"
          className="rounded-md border border-zinc-700 px-2 py-1 text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200"
        >
          <span className="flex items-center gap-1.5"><Icon name="database" size={12} /> database</span>
        </Link>
      )}
      <button
        onClick={() => setMcpOpen(true)}
        title="MCP tokens — generate, reveal once, revoke (MCP clients authenticate with these)"
        className="rounded-md border border-zinc-700 px-2 py-1 text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200"
      >
        MCP
      </button>
      <button
        onClick={() => setToken(null)}
        title="Log off this browser"
        className="rounded-md border border-zinc-700 px-2 py-1 text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200"
      >
        log off
      </button>
      {mcpOpen && <MCPPanel me={me} onClose={() => setMcpOpen(false)} />}
    </span>
  );
}