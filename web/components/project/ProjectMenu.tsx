"use client";

/**
 * ProjectMenu — the per-bucket project actions (nav-unification, phase 7):
 * the "more" button on a grid bucket header (engine calls
 * GridBridge.openProjectMenu(name, rect); GridCardsShell renders this).
 *
 * Actions (server: lifecycle is projects-only — mutuals never get these):
 *   Active board     → Mark as delivered… · Archive…  (two-step confirm)
 *   Delivered board  → Restore to active
 *   Archived board   → Restore to active
 *
 * Semantics = the legacy graph engine's (retired in phase 7), promoted to the
 * shared React pattern (D5): one menu, one toast, one Undo.
 *   - deliver  → locked, read-only (details + reports); jobs stay filed;
 *                UNDO = restore (a reason is recorded)
 *   - archive  → moves to the Archived board; jobs/goal/members/reports
 *                preserved; UNDO = unarchive
 *
 * Same contract as MoveMenu: Escape · outside-click · busy guard ·
 * self-contained styling (tokens.css variables → Dark + Slate).
 */
import { useEffect, useRef, useState } from "react";
import { moveToast, type MoveAnchor } from "../move/MoveMenu";
import { Icon } from "../chrome/icons";

export type ProjectMenuRef = {
  name: string;
  board: "active" | "delivered" | "archived";
  members: { username: string; role: string }[];
};

const HINT_DELIVER =
  "Delivered is locked — read-only (details and reports). Jobs stay filed. Undo restores the project to the active board.";
const HINT_ARCHIVE =
  "It moves to the Archived board. Jobs, goal, members, and reports are preserved. Undo restores it to the active board.";

export function ProjectMenu({
  proj,
  anchor,
  onDeliver,
  onArchive,
  onUndeliver,
  onUnarchive,
  onRefresh,
  onClose,
}: {
  proj: ProjectMenuRef;
  anchor: MoveAnchor;
  onDeliver: () => Promise<unknown>;
  onArchive: () => Promise<unknown>;
  onUndeliver: () => Promise<unknown>;
  onUnarchive: () => Promise<unknown>;
  onRefresh: () => Promise<void> | void;
  onClose: () => void;
}) {
  const popRef = useRef<HTMLDivElement>(null);
  const [confirm, setConfirm] = useState<null | "deliver" | "archive">(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const nameRef = useRef(proj.name);
  nameRef.current = proj.name;

  /* position after first paint (measured height) — the MoveMenu rule. Must
     re-run when `confirm` toggles: the confirm block GROWS the menu, and a
     one-shot measurement against the short 2-item state left the confirm
     buttons below the viewport for low anchors (user-reported: the Archive
     action unclickable). Re-clamping keeps the grown menu fully in-viewport
     (MoveMenu instead self-limits with max-height + inner scroll). */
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
  }, [anchor, confirm]);

  /* Escape · outside-click */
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

  const errMsg = (e: unknown) => (e && (e as Error).message ? (e as Error).message : String(e));
  const nm = () => nameRef.current;

  /** run an action, refresh the shell, toast (with undo where it applies) */
  async function run(
    label: string,
    fn: () => Promise<unknown>,
    toastMsg: string,
    icon: "check" | "x" | "folder" | "refresh" | "lock" | "database",
    undo?: () => Promise<void>,
    undoMsg?: string,
  ) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    try {
      await fn();
      await onRefresh();
      onClose();
      moveToast(toastMsg, icon, undo ? { undo: async () => { try { await undo(); await onRefresh(); moveToast(undoMsg || "undone", "refresh"); } catch (e) { moveToast("undo failed: " + errMsg(e), "x"); } } } : undefined);
    } catch (e) {
      moveToast(label + " failed: " + errMsg(e), "x");
      setBusy(false);
      busyRef.current = false;
    }
  }

  const item =
    "flex items-center gap-2.5 w-full border-0 bg-transparent text-left font-size-inherit px-3 py-2 rounded-[7px] cursor-pointer text-zinc-200 hover:bg-white/[0.09] font-[inherit] text-[12.5px]";
  const itemDanger = "flex items-center gap-2.5 w-full border-0 bg-transparent text-left px-3 py-2 rounded-[7px] cursor-pointer text-[12.5px] hover:bg-white/[0.09] font-[inherit] text-rose-300/90";
  const btnPrimary =
    "border-0 rounded-[7px] px-3.5 py-1.5 text-[12px] font-semibold cursor-pointer bg-zinc-100 text-zinc-950 hover:bg-white disabled:opacity-40 font-[inherit]";
  const btnGhost =
    "border-0 bg-transparent rounded-[7px] px-3 py-1.5 text-[12px] cursor-pointer text-zinc-400 hover:bg-white/[0.09] hover:text-zinc-200 font-[inherit]";

  return (
    <div
      ref={popRef}
      role="menu"
      aria-label={"Project actions — " + proj.name}
      className="fixed z-[260] min-w-[248px] max-w-[340px] bg-[var(--panel-solid,#141417)] border border-[var(--border-hi,#3f3f46)] rounded-[11px] shadow-[0_14px_40px_rgba(0,0,0,0.55)] p-2 text-zinc-100"
      style={{ left: -9999, top: -9999 }}
    >
      <div className="flex items-center gap-2 px-2.5 pt-1.5 pb-2 mb-1 border-b border-[var(--border,#27272a)] text-[10.5px] font-bold tracking-[0.05em] uppercase text-zinc-400">
        <Icon name="folder" size={14} />
        <span className="truncate">{proj.name}</span>
      </div>

      {confirm === null && proj.board === "active" && (
        <>
          <button type="button" role="menuitem" className={item} disabled={busy} onClick={() => setConfirm("deliver")}>
            <Icon name="lock" size={15} className="text-zinc-400 shrink-0" />
            Mark as delivered…
          </button>
          <button type="button" role="menuitem" className={item} disabled={busy} onClick={() => setConfirm("archive")}>
            <Icon name="database" size={15} className="text-zinc-400 shrink-0" />
            Archive…
          </button>
        </>
      )}

      {confirm === null && (proj.board === "delivered" || proj.board === "archived") && (
        <button
          type="button"
          role="menuitem"
          className={item}
          disabled={busy}
          onClick={() =>
            run(
              "restore",
              proj.board === "delivered" ? onUndeliver : onUnarchive,
              `“${nm()}” restored to the active board`,
              "refresh",
            )
          }
        >
          <Icon name="refresh" size={15} className="text-zinc-400 shrink-0" />
          Restore to active
        </button>
      )}

      {confirm !== null && (
        <div className="px-1 pt-1">
          <div className="px-1.5 pb-2 text-[12px] leading-relaxed text-zinc-400">
            {confirm === "deliver" ? (
              <>
                <b className="font-semibold text-zinc-200">Mark “{proj.name}” as delivered?</b> <br />
                {HINT_DELIVER}
              </>
            ) : (
              <>
                <b className="font-semibold text-zinc-200">Archive “{proj.name}”?</b> <br />
                {HINT_ARCHIVE}
              </>
            )}
          </div>
          <div className="flex items-center gap-2 px-1 py-1.5">
            <button type="button" className={btnGhost} onClick={() => setConfirm(null)} disabled={busy}>
              Cancel
            </button>
            <span className="flex-1" />
            <button
              type="button"
              className={btnPrimary}
              disabled={busy}
              onClick={() =>
                confirm === "deliver"
                  ? run(
                      "deliver",
                      onDeliver,
                      `“${nm()}” delivered — on the Delivered board`,
                      "lock",
                      async () => {
                        await onUndeliver();
                      },
                      `“${nm()}” restored to the active board`,
                    )
                  : run(
                      "archive",
                      onArchive,
                      `“${nm()}” archived — on the Archived board`,
                      "database",
                      async () => {
                        await onUnarchive();
                      },
                      `“${nm()}” restored to the active board`,
                    )
              }
            >
              {confirm === "deliver" ? "Mark delivered" : "Archive"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
