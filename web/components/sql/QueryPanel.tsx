"use client";

/**
 * /sql Query mode — the read-only console: a SQL editor with example
 * queries (click to load), a row limit, and a results grid. The backend
 * (core/sqlbrowser._assert_select_only) enforces SELECT-only; the UI just
 * reports what it says.
 */
import { useState } from "react";
import { api, SqlQueryResult } from "../../lib/api";
import { Grid } from "./Grid";

// Curated against the dokkaebi schema — "how do I get this data?" in one click.
export const EXAMPLES: { title: string; sql: string }[] = [
  {
    title: "Jobs, newest first",
    sql: "SELECT id, task, status, work_type, project, progress, updated_at\nFROM jobs\nORDER BY updated_at DESC\nLIMIT 25",
  },
  {
    title: "Work log for one job (events)",
    sql: "SELECT seq, type, text, data, created_at\nFROM events\nWHERE job_id = '<JOB_ID>'\nORDER BY seq",
  },
  {
    title: "Agents → jobs rollup",
    sql: "SELECT a.name, a.provider, a.model, COUNT(j.id) AS jobs\nFROM agents a\nJOIN jobs j ON j.agent_id = a.id\nGROUP BY a.id\nORDER BY jobs DESC",
  },
  {
    title: "MCP connections + tool-call volume",
    sql: "SELECT client_name, transport, tool_calls, errors, started_at\nFROM mcp_sessions\nORDER BY started_at DESC\nLIMIT 25",
  },
  {
    title: "Token & cost rollup",
    sql: "SELECT task, status, tokens_in, tokens_out, cost_usd\nFROM jobs\nORDER BY cost_usd DESC\nLIMIT 25",
  },
  {
    title: "Rows per table",
    sql: "SELECT 'jobs' AS table, COUNT(*) AS rows FROM jobs\nUNION ALL SELECT 'events', COUNT(*) FROM events\nUNION ALL SELECT 'agents', COUNT(*) FROM agents\nUNION ALL SELECT 'mcp_sessions', COUNT(*) FROM mcp_sessions\nUNION ALL SELECT 'summaries', COUNT(*) FROM summaries",
  },
];

export function QueryPanel() {
  const [sql, setSql] = useState(EXAMPLES[0].sql);
  const [limit, setLimit] = useState(100);
  const [result, setResult] = useState<SqlQueryResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  async function run() {
    if (!sql.trim() || busy) return;
    setBusy(true);
    setErr("");
    try {
      setResult(await api.sqlQuery(sql.trim(), limit));
    } catch (e: any) {
      if (e.auth) {
        location.href = "/";
        return;
      }
      setResult(null);
      setErr(e.message || String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      {/* examples + limit */}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-1.5 text-[11px] text-zinc-500">
          examples
          <select
            defaultValue=""
            onChange={(e) => {
              const ex = EXAMPLES.find((x) => x.title === e.target.value);
              if (ex) {
                setSql(ex.sql);
                setErr("");
                setResult(null);
              }
            }}
            className="rounded-md border border-zinc-700 bg-zinc-950 px-1.5 py-1 text-[11px] text-zinc-300 outline-none"
          >
            <option value="" disabled>
              pick one…
            </option>
            {EXAMPLES.map((ex) => (
              <option key={ex.title} value={ex.title}>
                {ex.title}
              </option>
            ))}
          </select>
        </label>
        <label className="ml-auto flex items-center gap-1.5 text-[11px] text-zinc-500">
          max rows
          <select
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value))}
            className="rounded-md border border-zinc-700 bg-zinc-950 px-1.5 py-1 text-[11px] text-zinc-300 outline-none"
          >
            {[25, 50, 100, 200, 500].map((l) => (
              <option key={l} value={l}>
                {l}
              </option>
            ))}
          </select>
        </label>
      </div>

      {/* editor */}
      <textarea
        value={sql}
        onChange={(e) => setSql(e.target.value)}
        rows={5}
        spellCheck={false}
        className="w-full resize-y rounded-lg border border-zinc-800 bg-zinc-950/80 p-3 font-mono text-[12px] leading-relaxed text-zinc-200 outline-none focus:border-zinc-500"
      />

      <div className="mt-2 flex flex-wrap items-center gap-3">
        <button
          onClick={run}
          disabled={busy || !sql.trim()}
          className="rounded-md border border-sky-400/40 bg-sky-400/10 px-4 py-1.5 text-xs font-semibold text-sky-200 transition-colors hover:bg-sky-400/20 disabled:opacity-40"
        >
          {busy ? "running…" : "▶ run"}
        </button>
        <span className="text-[10.5px] text-zinc-600">
          read-only — one SELECT per run (the server rejects anything else)
        </span>
        {result && (
          <span className="ml-auto font-mono text-[10.5px] text-zinc-500">
            {result.rowcount} rows · {result.duration_ms} ms
            {result.truncated && (
              <span className="ml-2 text-amber-300/90">
                hit the row cap — there may be more
              </span>
            )}
          </span>
        )}
      </div>

      {err && (
        <div className="mt-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          {err.replace(/^400 /, "")}
        </div>
      )}

      {result && !err && (
        <div className="mt-3">
          <Grid columns={result.columns} rows={result.rows} />
        </div>
      )}
    </div>
  );
}
