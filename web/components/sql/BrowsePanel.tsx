"use client";

/**
 * /sql Browse mode — one table: column definitions, a page of rows, and
 * pagination (limit + offset) against the live total.
 */
import type { SqlTableDetail } from "../../lib/api";
import { Grid } from "./Grid";

const LIMITS = [25, 50, 100, 200, 500];

type Props = {
  detail: SqlTableDetail | null;
  busy: boolean;
  err: string;
  limit: number;
  onPrev: () => void;
  onNext: () => void;
  onLimit: (l: number) => void;
};

export function BrowsePanel({ detail, busy, err, limit, onPrev, onNext, onLimit }: Props) {
  if (!detail && !err) {
    return (
      <div className="rounded-xl border border-dashed border-zinc-800 p-8 text-center text-xs text-zinc-600">
        {busy ? "loading table…" : "pick a table on the left to browse its rows"}
      </div>
    );
  }

  const from = detail ? detail.offset + 1 : 0;
  const to = detail ? detail.offset + detail.rows.length : 0;

  return (
    <div>
      {err && (
        <div className="mb-3 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          {err}
        </div>
      )}
      {detail && (
        <>
          {/* column definitions */}
          <div className="mb-3 flex flex-wrap gap-1.5">
            {detail.columns.map((c) => (
              <span
                key={c.name}
                title={`${c.type}${c.nullable ? " · nullable" : " · NOT NULL"}`}
                className="rounded-md border border-zinc-800 bg-zinc-950/80 px-2 py-1 font-mono text-[10.5px] text-zinc-400"
              >
                {c.name}
                <span className="ml-1.5 text-zinc-600">{c.type}</span>
              </span>
            ))}
          </div>

          <Grid columns={detail.columns.map((c) => c.name)} rows={detail.rows} />

          {/* pagination footer */}
          <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-2 text-[11.5px] text-zinc-500">
            <span className="font-mono">
              rows {from.toLocaleString()}–{to.toLocaleString()} of {detail.total.toLocaleString()}
            </span>
            <label className="flex items-center gap-1.5">
              per page
              <select
                value={limit}
                onChange={(e) => onLimit(Number(e.target.value))}
                className="rounded-md border border-zinc-700 bg-zinc-950 px-1.5 py-0.5 text-[11px] text-zinc-300 outline-none"
              >
                {LIMITS.map((l) => (
                  <option key={l} value={l}>
                    {l}
                  </option>
                ))}
              </select>
            </label>
            <div className="ml-auto flex items-center gap-1.5">
              <button
                onClick={onPrev}
                disabled={busy || detail.offset === 0}
                className="rounded-md border border-zinc-700 px-2.5 py-1 text-zinc-300 transition-colors hover:border-zinc-500 disabled:opacity-40"
              >
                ← prev
              </button>
              <button
                onClick={onNext}
                disabled={busy || to >= detail.total}
                className="rounded-md border border-zinc-700 px-2.5 py-1 text-zinc-300 transition-colors hover:border-zinc-500 disabled:opacity-40"
              >
                next →
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
