"use client";

/**
 * Surface bar — the ONE light-grey bar at the top of every surface
 * (nav-unification DEPLOY_PLAN phase 1; mockup app-rail v3 `.chead`).
 *
 *  · title · crumb · surface switch · right-side context (group-by…)
 *  · the surface switch is the single source of truth for the active surface:
 *    the highlight always follows the shell's `view` pref, so switching
 *    screens never strands a highlight (the mockup's `show()` fix).
 *  · sticky: always visible while the surface content scrolls.
 *
 * Shared pieces (Seg · Crumb) are exported so every page composes
 * the SAME bar — one visual language, no per-page headers.
 */
import Link from "next/link";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Icon, type IconName } from "./icons";

export type SurfaceOpt = { value: string; label: string; icon?: IconName };

export function SurfaceBar({
  title,
  crumb,
  surfaces,
  active,
  onSurface,
  right,
}: {
  title: React.ReactNode;
  crumb?: React.ReactNode;
  surfaces?: SurfaceOpt[];
  active?: string;
  onSurface?: (v: string) => void;
  right?: React.ReactNode;
}) {
  // Nav-unification phase 2: when the shell owns a slot (#surface-bar-slot —
  // AppShell's full-width sticky row right of the app rail) the bar portals
  // into it, so it spans rail→window edge on EVERY surface — including the
  // ones where the containers Sidebar is visible (board-kanban, /reporting).
  // No slot (login screen) → render inline, exactly as before.
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  useEffect(() => setSlot(document.getElementById("surface-bar-slot")), []);
  const header = (
    <header className="sticky top-0 z-30 flex flex-wrap items-center gap-2.5 border-b border-zinc-800/80 bg-zinc-900/70 px-4 py-3 backdrop-blur">
      <h1 className="text-[14.5px] font-bold text-zinc-100">{title}</h1>
      {crumb}
      {surfaces && surfaces.length > 0 && <Seg items={surfaces} value={active} onChange={onSurface} />}
      <span className="min-w-0 flex-1" aria-hidden />
      {right && <span className="flex flex-wrap items-center gap-2.5">{right}</span>}
    </header>
  );
  return slot ? createPortal(header, slot) : header;
}

/** Segmented control (mockup `.seg`) — the surface switcher + group-by. */
export function Seg({
  items,
  value,
  onChange,
}: {
  items: { value: string; label: string; icon?: IconName; count?: number | string }[];
  value?: string;
  onChange?: (v: string) => void;
}) {
  return (
    <span className="flex items-center gap-0.5 rounded-lg border border-zinc-800 bg-zinc-950/70 p-0.5">
      {items.map((s) => (
        <button
          key={s.value}
          onClick={() => onChange?.(s.value)}
          aria-pressed={value === s.value}
          className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs transition-colors ${
            value === s.value ? "bg-zinc-100 font-semibold text-zinc-950" : "text-zinc-400 hover:text-zinc-200"
          }`}
        >
          {s.icon && <Icon name={s.icon} size={14} />}
          {s.label}
          {s.count !== undefined && (
            <span className={value === s.value ? "text-zinc-500" : "text-zinc-600"}>{s.count}</span>
          )}
        </button>
      ))}
    </span>
  );
}

/** Breadcrumb after the title — e.g. the project a job belongs to. */
export function Crumb({ name, href }: { name: string; href?: string }) {
  const inner = (
    <>
      <Icon name="chevron" size={12} className="shrink-0 text-zinc-600" />
      <b className="truncate font-semibold text-zinc-300">{name}</b>
    </>
  );
  return (
    <span className="flex min-w-0 items-center gap-1.5 text-xs text-zinc-500">
      {href ? (
        <Link href={href} className="flex min-w-0 items-center gap-1.5 hover:text-zinc-300">
          {inner}
        </Link>
      ) : (
        inner
      )}
    </span>
  );
}
