"use client";

/**
 * MoveMenu — the approved "Move this job to…" menu (nav-unification, D5)
 * as ONE shared React component, mounted on every card surface:
 *   - grid minicards + the incoming dock — engine move buttons call
 *     GridBridge.openMoveMenu(id6, anchorRect); GridCardsShell renders this,
 *   - classic board job cards — web/app/page.tsx renders this directly.
 *
 * The grid engine's former vanilla popover (web/public/grid-cards/core.js)
 * is retired: one menu, one toast, one Undo, on every surface.
 *
 * Semantics (approved mockup behavior — the 39-assertion movetest suite):
 *   - destinations = ACTIVE projects + mutual swarms (mutuals first, ⇌ tag);
 *     archived/delivered are never offered (server-locked), own project out;
 *   - "Unsorted — the incoming tray" only for a job that IS in a project;
 *   - "or create a project and file it there" — name + GOAL (server rule:
 *     kind=project requires a goal);
 *   - every move is UNDO-able from the toast (the visible "it happened");
 *   - Cancel button · Escape · outside-click · single instance;
 *   - the card BODY still opens the job — only the small move button acts.
 *
 * Styling is self-contained (tokens.css variables → Dark + Slate both work),
 * so the component works on any surface without engine CSS.
 */

import { useEffect, useRef, useState } from "react";
import { Icon } from "../chrome/icons";

/* Note: no react-dom portal (the app has no @types/react-dom): the menu is
   position:fixed, so rendering it inline at the host's spot escapes the layout
   the same way — no transformed ancestors on either surface. */

export type MoveDest = { name: string; kind: "project" | "mutual" };
export type MoveJobRef = { id: string; task: string; project: string | null };
export type MoveAnchor = { left: number; right: number; top: number; bottom: number };
export type MoveFn = (id: string, project: string | null) => Promise<unknown>;
export type CreateFn = (name: string, goal: string) => Promise<unknown>;

/* ── self-contained styling (menu + toast), both app themes ───────────── */

const STYLE_ID = "doka-move-css";
const CSS = `
.doka-move{
  position: fixed; z-index: 260; min-width: 262px; max-width: 340px;
  max-height: 70vh; overflow: auto;
  display: flex; flex-direction: column; gap: 2px;
  background: var(--panel-solid, #141417); border: 1px solid var(--border-hi, #3f3f46); border-radius: 11px;
  box-shadow: 0 14px 40px rgba(0, 0, 0, 0.55); padding: 6px;
  color: var(--t1, #f4f4f5); font-size: 13px; line-height: 1.55;
  font-family: ui-sans-serif, system-ui, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
}
.doka-mph{
  display: flex; align-items: center; gap: 7px;
  padding: 6px 8px 7px; margin-bottom: 4px; border-bottom: 1px solid var(--border, #27272a);
  font-size: 10.5px; font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase; color: var(--t3, #a1a1aa);
}
.doka-mph svg{ flex: none; }
.doka-mpi{
  display: flex; align-items: center; gap: 8px; width: 100%;
  border: 0; background: transparent; color: var(--t1, #f4f4f5);
  font-size: 12.5px; line-height: 1.35; padding: 6.5px 9px; border-radius: 7px; cursor: pointer; text-align: left;
  font-family: inherit;
}
.doka-mpi:hover, .doka-mpi:focus{ background: rgba(244, 244, 245, 0.09); outline: none; }
.doka-mpi svg{ color: var(--t3, #a1a1aa); flex: none; }
.doka-mlbl{ flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.doka-mtag{ flex: none; font-size: 11px; color: var(--violet, #a78bfa); }
.doka-mpi.doka-busy{ opacity: 0.5; pointer-events: none; }
.doka-mpnew{ display: flex; flex-direction: column; gap: 5px; margin-top: 4px; padding-top: 7px; border-top: 1px solid var(--border, #27272a); }
.doka-mpnlabel{ font-size: 10px; font-weight: 650; letter-spacing: 0.08em; text-transform: uppercase; color: var(--t5, #71717a); }
.doka-mpnew input{
  font-size: 12px; color: var(--t1, #f4f4f5); background: var(--panel-deep, rgba(9, 9, 11, 0.72));
  border: 1px solid var(--border, #27272a); border-radius: 7px; padding: 5px 9px; outline: none; font-family: inherit;
}
.doka-mpnew input::placeholder{ color: var(--t5, #71717a); }
.doka-mpnew input:focus{ border-color: var(--border-hi, #3f3f46); }
.doka-mpcancel{
  margin-top: 5px; border: 0; background: transparent; color: var(--t3, #a1a1aa);
  font-size: 11px; padding: 4px 8px; border-radius: 7px; cursor: pointer; font-family: inherit; width: 100%;
}
.doka-mpcancel:hover{ color: var(--t1, #f4f4f5); background: rgba(244, 244, 245, 0.09); }
#doka-mtoast-root{ position: fixed; right: 14px; bottom: 14px; z-index: 300; display: flex; flex-direction: column; gap: 8px; }
.doka-mtoast{
  display: flex; align-items: center; gap: 8px;
  background: var(--panel-solid, #141417); border: 1px solid var(--border-hi, #3f3f46); border-radius: 9px;
  padding: 9px 13px; box-shadow: 0 12px 32px rgba(0, 0, 0, 0.5);
  max-width: 380px; animation: doka-mtoast-in 0.18s ease-out;
  font-family: ui-sans-serif, system-ui, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  font-size: 12.5px; color: var(--t2, #d4d4d8);
}
.doka-mtoast .doka-mti{ flex: none; display: inline-flex; color: var(--t3, #a1a1aa); }
.doka-mtoast .doka-mti svg{ display: block; width: 15px; height: 15px; }
.doka-mtoast.doka-out{ opacity: 0; transition: opacity 0.3s; }
.doka-mtoast .doka-undo{
  flex: none; border: 1px solid var(--border-hi, #3f3f46); background: transparent; color: var(--t2, #d4d4d8);
  font-size: 11.5px; padding: 3px 10px; border-radius: 6px; cursor: pointer; font-family: inherit;
}
.doka-mtoast .doka-undo:hover{ color: var(--t1, #f4f4f5); background: rgba(244, 244, 245, 0.09); }
@keyframes doka-mtoast-in{ from{ transform: translateY(8px); opacity: 0; } to{ transform: none; opacity: 1; } }
`;

function ensureCss() {
  if (typeof document === "undefined") return;
  if (!document.getElementById(STYLE_ID)) {
    const s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = CSS;
    document.head.appendChild(s);
  }
}

/* ── the shared toast — action feedback with UNDO (survives menu close) ── */

const T_IC: Record<string, string> = {
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>',
  x: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>',
  folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/></svg>',
  refresh: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/></svg>',
  lock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>',
  database: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5"/><path d="M3 12a9 3 0 0 0 18 0"/></svg>',
};

function toastRoot(): HTMLDivElement | null {
  if (typeof document === "undefined") return null;
  let r = document.getElementById("doka-mtoast-root") as HTMLDivElement | null;
  if (!r) {
    r = document.createElement("div");
    r.id = "doka-mtoast-root";
    document.body.appendChild(r);
  }
  return r;
}

/** Shared action toast (grid + board + dock). `undo` extends the life to 6.5s. */
export function moveToast(
  msg: string,
  icon: "check" | "x" | "folder" | "refresh" | "lock" | "database" = "check",
  opts?: { undo?: () => void | Promise<void> },
) {
  ensureCss();
  const root = toastRoot();
  if (!root) return;
  const t = document.createElement("div");
  t.className = "doka-mtoast";
  const ico = document.createElement("span");
  ico.className = "doka-mti";
  ico.innerHTML = T_IC[icon] || T_IC.check;
  const span = document.createElement("span");
  span.textContent = msg;
  t.append(ico, span);
  if (opts && typeof opts.undo === "function") {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "doka-undo";
    b.textContent = "Undo";
    b.addEventListener("click", () => {
      b.disabled = true;
      const done = opts.undo!();
      if (done && typeof (done as Promise<void>).then === "function") {
        (done as Promise<void>).catch(() => {}).then(() => t.remove());
      } else t.remove();
    });
    t.appendChild(b);
  }
  root.appendChild(t);
  setTimeout(() => {
    t.classList.add("doka-out");
    setTimeout(() => t.remove(), 320);
  }, opts && typeof opts.undo === "function" ? 6500 : 2800);
}

/* ── the menu ─────────────────────────────────────────────────────────── */

export function MoveMenu({
  job,
  destinations,
  anchor,
  onMove,
  onCreate,
  onRefresh,
  onClose,
}: {
  job: MoveJobRef;
  destinations: MoveDest[];
  anchor: MoveAnchor;
  onMove: MoveFn;
  onCreate: CreateFn;
  onRefresh: () => Promise<void> | void;
  onClose: () => void;
}) {
  const popRef = useRef<HTMLDivElement>(null);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [goal, setGoal] = useState("");
  const busyRef = useRef(false);
  const jobRef = useRef(job);
  jobRef.current = job;

  useEffect(() => {
    ensureCss();
  }, []);

  /* position after first paint (measured height): right of the trigger card,
     flip left when it would overflow, clamp top — the engine's rule */
  useEffect(() => {
    const pop = popRef.current;
    if (!pop) return;
    const vw = window.innerWidth || 1200;
    const vh = window.innerHeight || 800;
    const r = pop.getBoundingClientRect();
    let left = anchor.right + 8;
    if (left + r.width > vw - 8) left = Math.max(8, anchor.left - r.width - 8);
    let top = Math.min(anchor.top, vh - r.height - 8);
    if (top < 8) top = 8;
    pop.style.left = left + "px";
    pop.style.top = top + "px";
  }, [anchor]);

  /* Cancel button · Escape · outside-click · single instance (one at a time) */
  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      const pop = popRef.current;
      if (pop && e.target instanceof Node && !pop.contains(e.target)) onClose();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("mousedown", onDown, true);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown, true);
      document.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  const short = () => {
    const t = jobRef.current.task || "";
    return t.slice(0, 44) + (t.length > 44 ? "…" : "");
  };
  const errMsg = (e: unknown) => (e && (e as Error).message ? (e as Error).message : String(e));

  /** move to an existing destination; null = the unsorted tray. UNDO in the toast. */
  async function pick(dest: string | null) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    const j = jobRef.current;
    const prev = j.project || null;
    try {
      await onMove(j.id, dest);
      await onRefresh();
      onClose();
      moveToast(`“${short()}” → ${dest || "unsorted"}`, "check", {
        undo: async () => {
          try {
            await onMove(j.id, prev);
            await onRefresh();
            moveToast("undone — back in " + (prev || "unsorted"), "refresh");
          } catch (e) {
            moveToast("undo failed: " + errMsg(e), "x");
          }
        },
      });
    } catch (e) {
      moveToast("move failed: " + errMsg(e), "x");
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  /** create a project (name + GOAL — server rule) and file the job in it */
  async function createAndMove() {
    if (busyRef.current) return;
    const n = name.trim();
    const g = goal.trim();
    if (!n) {
      moveToast("give the project a name first", "x");
      return;
    }
    if (!g) {
      moveToast("a project needs a goal — the endstate it must reach", "x");
      return;
    }
    busyRef.current = true;
    setBusy(true);
    const j = jobRef.current;
    try {
      await onCreate(n, g);
      await onMove(j.id, n);
      await onRefresh();
      onClose();
      moveToast(`created “${n}” and filed the job in`, "folder");
    } catch (e) {
      moveToast("create failed: " + errMsg(e), "x");
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  return (
    <div
      ref={popRef}
      className={"doka-move" + (busy ? " doka-busyall" : "")}
      role="menu"
      aria-label="Move this job"
      style={{ left: anchor.right + 8, top: anchor.top }}
      onMouseDown={(e) => {
        if (e.target === popRef.current) onClose();
      }}
    >
      <div className="doka-mph">
        <Icon name="move" size={14} />
        <span>Move this job to…</span>
      </div>
      {destinations.map((d) => (
        <button
          key={d.name}
          type="button"
          className={"doka-mpi" + (busy ? " doka-busy" : "")}
          onClick={() => pick(d.name)}
        >
          <Icon name={d.kind === "mutual" ? "layers" : "folder"} size={14} />
          <span className="doka-mlbl">{d.name}</span>
          {d.kind === "mutual" && (
            <span className="doka-mtag" title="mutual swarm — shared bucket">
              ⇌
            </span>
          )}
        </button>
      ))}
      {job.project && (
        <button type="button" className={"doka-mpi" + (busy ? " doka-busy" : "")} onClick={() => pick(null)}>
          <Icon name="inbox" size={14} />
          <span className="doka-mlbl">Unsorted — the incoming tray</span>
        </button>
      )}
      <div className="doka-mpnew">
        <span className="doka-mpnlabel">or create a project and file it there</span>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="project name"
          autoComplete="off"
          autoFocus
          onKeyDown={(e) => {
            if (e.key === "Enter") createAndMove();
          }}
        />
        <input
          value={goal}
          onChange={(e) => setGoal(e.target.value)}
          placeholder="goal — the endstate it must reach"
          autoComplete="off"
          onKeyDown={(e) => {
            if (e.key === "Enter") createAndMove();
          }}
        />
        <button type="button" className={"doka-mpi" + (busy ? " doka-busy" : "")} onClick={createAndMove}>
          <Icon name="plus" size={14} />
          <span className="doka-mlbl">Create + move</span>
        </button>
      </div>
      <button type="button" className="doka-mpcancel" onClick={onClose}>
        Cancel
      </button>
    </div>
  );
}
