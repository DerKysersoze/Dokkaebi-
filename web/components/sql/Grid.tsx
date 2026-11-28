"use client";

/**
 * Shared data grid for the SQL browser (/sql) — sticky header, horizontal
 * scroll, NULL/boolean/JSON-aware cells. Used by both Browse and Query.
 */

function renderCell(v: any): React.ReactNode {
  if (v === null || v === undefined) return <span className="italic text-zinc-600">NULL</span>;
  if (typeof v === "boolean")
    return <span className={v ? "text-emerald-300" : "text-rose-300"}>{String(v)}</span>;
  if (typeof v === "number") return String(v);
  if (typeof v === "object") {
    const s = JSON.stringify(v);
    return (
      <span className="whitespace-normal break-words text-amber-200/80" title={s}>
        {s.length > 140 ? s.slice(0, 140) + "…" : s}
      </span>
    );
  }
  return String(v);
}

export function Grid({
  columns,
  rows,
  maxHeight = "58vh",
}: {
  columns: string[];
  rows: Record<string, any>[];
  maxHeight?: string;
}) {
  return (
    <div className="overflow-auto rounded-lg border border-zinc-800 bg-zinc-950/60" style={{ maxHeight }}>
      <table className="min-w-full border-collapse text-left">
        <thead className="sticky top-0 z-10 bg-zinc-900">
          <tr>
            {columns.map((c) => (
              <th
                key={c}
                className="whitespace-nowrap border-b border-zinc-800 px-2.5 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-zinc-500"
              >
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && (
            <tr>
              <td colSpan={Math.max(columns.length, 1)} className="px-3 py-6 text-center text-[11.5px] text-zinc-600">
                no rows
              </td>
            </tr>
          )}
          {rows.map((r, i) => (
            <tr key={i} className="hover:bg-zinc-900/60">
              {columns.map((c) => (
                <td
                  key={c}
                  className="max-w-[420px] whitespace-nowrap border-b border-zinc-900 px-2.5 py-1 align-top font-mono text-[11px] text-zinc-300"
                >
                  {renderCell(r[c])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
