import { useEffect, useMemo, useState } from "react";
import type { SettingRow } from "../../lib/api";

export const inputCls =
  "rounded-md border border-zinc-700 bg-zinc-950 px-2 py-1.5 text-xs text-zinc-200 outline-none focus:border-zinc-400";

export const short = (id: string) => "#" + (id || "").slice(0, 6);

export function dur(a: string | null | undefined, b: string | null | undefined): string {
  if (!a || !b) return "";
  const s = Math.round((new Date(b).getTime() - new Date(a).getTime()) / 1000);
  if (s < 0) return "";
  if (s < 60) return `${s}s`;
  return `${Math.floor(s / 60)}m ${s % 60}s`;
}

export const fmt = (t: string | null, withTime = true) => {
  if (!t) return "—";
  const d = new Date(t);
  const base = d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return withTime ? `${base}, ${d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}` : base;
};

export function agoText(t: string): string {
  const s = Math.max(0, (Date.now() - new Date(t).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export function Tier({ kind }: { kind: "you" | "admin" }) {
  return (
    <span
      className={`whitespace-nowrap rounded border px-1.5 py-px text-[9.5px] font-bold uppercase tracking-wider ${
        kind === "you"
          ? "border-sky-400/35 bg-sky-400/10 text-sky-300"
          : "border-violet-400/40 bg-violet-400/10 text-violet-300"
      }`}
    >
      {kind === "you" ? "you · your workspace" : "admin · all users"}
    </span>
  );
}

export function SourceChip({ row }: { row?: SettingRow | null }) {
  if (!row) return null; // rows load async — never render before the view exists
  return (
    <span
      title={row.source === "saved" ? "saved override — wins over env" : `environment default (${JSON.stringify(row.default)})`}
      className={`rounded border px-1.5 py-px text-[9.5px] font-bold uppercase tracking-wider ${
        row.source === "saved"
          ? "border-emerald-400/40 bg-emerald-400/10 text-emerald-300"
          : "border-zinc-700 bg-zinc-950 text-zinc-500"
      }`}
    >
      {row.source === "saved" ? "saved" : `env: ${JSON.stringify(row.default)}`}
    </span>
  );
}

export function SetRow({
  title, desc, children, disabled = false,
}: { title: string; desc: React.ReactNode; children: React.ReactNode; disabled?: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-dashed border-zinc-800/70 px-3 py-3 first:rounded-t-xl last:border-b-0 last:rounded-b-xl [&:first-of-type]:border-t-0">
      <div className="min-w-[220px] flex-1 basis-64">
        <b className="mb-0.5 block text-[13px] font-semibold text-zinc-200">{title}</b>
        <span className="block text-[11.5px] leading-snug text-zinc-500">{desc}</span>
      </div>
      <div className={`ml-auto flex flex-wrap items-center justify-end gap-2 ${disabled ? "opacity-40" : ""}`}>
        {children}
      </div>
    </div>
  );
}

export function SectionError({ msg }: { msg?: string }) {
  return msg ? <p className="mt-2 px-3 text-[11px] leading-4 text-rose-400">{msg}</p> : null;
}

export function NumField({
  value, min = 1, max = 9_999_999, unit, disabled, onCommit, placeholder,
}: { value: number | string | undefined; min?: number; max?: number; unit: string; disabled?: boolean; onCommit: (v: number) => void; placeholder?: string }) {
  const [txt, setTxt] = useState<string>(value == null ? "" : String(value));
  useEffect(() => setTxt(value == null ? "" : String(value)), [value]);
  const commit = () => {
    const n = Number(txt);
    if (Number.isFinite(n) && n >= min && n <= max) {
      if (n !== Number(value)) onCommit(n);
    } else setTxt(String(value));
  };
  return (
    <>
      <input
        value={txt}
        disabled={disabled}
        onChange={(e) => setTxt(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => e.key === "Enter" && commit()}
        className={`${inputCls} w-[86px] text-right font-mono`}
      />
      <span className="text-[11px] text-zinc-500">{unit}</span>
    </>
  );
}

export function Toggle({ on, onChange, disabled }: { on: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <button
      role="switch"
      aria-checked={on}
      disabled={disabled}
      onClick={() => onChange(!on)}
      className={`relative h-5 w-[34px] shrink-0 rounded-full border transition-colors ${
        on ? "border-emerald-400/50 bg-emerald-500/25" : "border-zinc-700 bg-zinc-900"
      }`}
    >
      <span
        className={`absolute top-[3px] left-[3px] h-3.5 w-3.5 rounded-full transition-transform ${
          on ? "translate-x-4 bg-emerald-300" : "bg-zinc-500"
        }`}
      />
    </button>
  );
}

export function ChainEditor({ value, disabled, onCommit, cred }: { value: string; disabled?: boolean; onCommit: (v: string) => void; cred?: Record<string, boolean> }) {
  const [txt, setTxt] = useState(value);
  useEffect(() => setTxt(value), [value]);
  const entries = useMemo(
    () =>
      txt
        .split(",")
        .map((p) => p.trim())
        .filter(Boolean),
    [txt],
  );
  return (
    <span className="flex max-w-[560px] flex-wrap items-center justify-end gap-1.5">
      {entries.map((e, i) => {
        // D5 credential dots (docs/models-keys-plan.md): a cloud hop with no
        // key (saved OR env) is SKIPPED by the digest walk — make that visible.
        const provider = e.split(":")[0].trim();
        const missing = !!cred && provider in cred && !cred[provider];
        return (
          <span
            key={i}
            title={missing ? `no ${provider} credentials — this hop is skipped (add a key under Provider API keys)` : e}
            className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 font-mono text-[11px] ${
              missing ? "border-amber-400/40 bg-amber-400/[0.07] text-amber-200/90" : "border-sky-400/30 bg-sky-400/[0.07] text-zinc-200"
            }`}
          >
            {missing && <span className="h-1.5 w-1.5 rounded-full bg-amber-400/80" title="skipped — no key" />}
            {e}
          </span>
        );
      })}
      <span className="font-mono text-[10.5px] italic text-zinc-600">→ template (offline)</span>
      <input
        value={txt}
        disabled={disabled}
        onChange={(e) => setTxt(e.target.value)}
        onBlur={() => txt.trim() !== value && onCommit(txt.trim())}
        onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
        placeholder="provider:model,provider:model,…"
        className={`${inputCls} w-[240px] font-mono`}
      />
    </span>
  );
}
