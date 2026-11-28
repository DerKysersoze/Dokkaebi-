"use client";

/**
 * /sql left rail — the table list (phpMyAdmin's database panel):
 * name + row count per table, selection highlight, refresh.
 */
import type { SqlTable } from "../../lib/api";

type Props = {
  tables: SqlTable[] | null;
  selected: string | null;
  busy: boolean;
  onSelect: (name: string) => void;
  onRefresh: () => void;
};

export function TablesPanel({ tables, selected, busy, onSelect, onRefresh }: Props) {
  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-950/60">
      <div className="flex items-center justify-between border-b border-zinc-800/80 px-3 py-2">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">
          tables · {tables ? tables.length : "…"}
        </span>
        <button
          onClick={onRefresh}
          disabled={busy}
          title="Re-count rows"
          className="rounded-md border border-zinc-700 px-1.5 py-0.5 text-[11px] text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200 disabled:opacity-40"
        >
          {busy ? "…" : "↻"}
        </button>
      </div>
      <div className="max-h-[68vh] overflow-y-auto p-1.5">
        {!tables && <p className="px-2 py-4 text-center text-[11px] text-zinc-600">loading tables…</p>}
        {tables?.map((t) => (
          <button
            key={t.name}
            onClick={() => onSelect(t.name)}
            className={`mb-0.5 flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors ${
              selected === t.name
                ? "bg-sky-400/10 text-sky-200 ring-1 ring-inset ring-sky-400/30"
                : "text-zinc-400 hover:bg-zinc-800/60 hover:text-zinc-200"
            }`}
          >
            <span className="truncate font-mono text-[11.5px]">{t.name}</span>
            <span className="ml-auto shrink-0 font-mono text-[10px] text-zinc-600">
              {t.rows.toLocaleString()}
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}
