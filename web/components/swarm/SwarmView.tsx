"use client";

/**
 * Swarm view v2 — the spatial surface for the work flowing into Dokkaebi.
 *
 * Behavioral spec: docs/mockups/swarm-v2/index.html (approved 2026-11-25).
 * Plan: docs/swarm-v2.md (R1–R4, Q1–Q9 all locked).
 *
 * Model
 *  · a project folder is a CIRCLE; a mutual-swarm is a ROUNDED BUCKET BOX (⇌) —
 *    a job home with NO goal, shared out to project bubbles via job_links.
 *  · CLICK a circle to SELECT + EXPAND it: the board clears (ghosts), its jobs
 *    fan out as review cards with connector lines; the view auto-frames them.
 *    Closing (circle click / Esc / empty canvas) restores the exact prior view.
 *  · Drag a BUCKET job onto a project → SHARE (stays in bucket, link made) or
 *    MOVE (leaves bucket; breaks links with a listed + line-lit warning).
 *  · Three boards: Active / Delivered (locked, human-only) / Archived (delete).
 *  · Zoom (wheel at cursor) · pan (drag empty canvas) · fit · auto-arrange.
 *  · Free placement + a separation pass so bubbles slide apart; filters +
 *    search-to-frame ghost excluded circles.
 *
 * State is a per-browser convenience layer (lib/swarm.ts localStorage) and is
 * NEVER the source of truth — a deterministic default layout always stands in.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  api, CircleJob, Job, Member, ProjectKind, ProjectListItem,
  ProjectLevel, ProjectWindow, ProjectSummary,
} from "../../lib/api";
import { ago, ProviderTag, STATUS } from "../ui";
import { TONE_COLOR, WORKFLOW_META } from "../../lib/workflows";
import { useShell } from "../AppShell";
import { ReportPDF, ReportPDFHandle } from "../report/ReportPDF";
import {
  boardOf, cardLayout, circleRadius, clamp, defaultPos, fitToCircles, frameOpen,
  loadSwarm, PAGE, PlusCorner, plusZoneScreen, pushOutOfPlus, resolveCollisions,
  saveSwarm, screenToWorldRect, SwarmBoard, Viewport, WORLD, zoomAt, autoArrange,
  clampPanToContent, ContentBounds,
} from "../../lib/swarm";

const WORK_TYPES = ["code", "writing", "research", "data", "ops", "review", "support", "planning", "custom"];
// Report levels offered to users (2026-11-27, approved): short/medium dropped as
// redundant — detailed (stakeholder) + ludicrous (full record) only. The full
// ProjectLevel type stays in api.ts so archived older reports still load.
const LEVELS: ProjectLevel[] = ["detailed", "ludicrous"];
const RANGES: [ProjectWindow | "custom", string][] = [
  ["1h", "last hour"], ["1d", "last day"], ["1w", "last week"], ["1q", "last quarter"], ["custom", "custom range"],
];

function metaOf(t: string | null | undefined) {
  return WORKFLOW_META[t || "custom"] || WORKFLOW_META.custom;
}
function toneOf(t: string | null | undefined) {
  return TONE_COLOR[metaOf(t).tone] || TONE_COLOR.zinc;
}
function fmtTok(n: number | null | undefined) {
  if (n == null) return "—";
  if (n >= 1000) return (n / 1000).toFixed(n >= 10000 ? 0 : 1) + "k";
  return String(n);
}
function nowLabel() {
  return new Date().toISOString().slice(0, 16).replace("T", " ");
}
function slug(s: string) {
  return s.replace(/\s+/g, "-").toLowerCase();
}
function dl(name: string, text: string, type: string) {
  const b = new Blob([text], { type });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(b);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
function jobKey(j: Job) {
  return j.id;
}

type Circle = {
  name: string;
  kind: ProjectKind;
  goal: string | null;
  work_type_allow: string[] | null;
  members: Member[];
  archived: boolean; archived_by: string | null; archived_at: string | null;
  delivered: boolean; delivered_by: string | null; delivered_at: string | null;
  merged_into: string | null;
  job_count: number; shared_in_count: number;
  live: boolean;
  x: number; y: number; r: number;
};

type Toast = { id: number; msg: string; ttl: number; undo?: () => void; go?: { label: string; fn: () => void } };
type GenModal = {
  title: string;
  body?: React.ReactNode;
  kv?: [string, string][];
  extra?: React.ReactNode;
  actions: { label: string; cls?: string; fn: () => void; disabled?: boolean }[];
};

// ─────────────────────────────────────────────────────────────────────────────
export function SwarmView() {
  const { jobs, projects: rows, me, refresh } = useShell();

  // ── core board state (mirrors the mock's S) ──────────────────────────
  const [board, setBoard] = useState<SwarmBoard>("active");
  const [pos, setPos] = useState<Record<string, { x: number; y: number }>>({});
  const [view, setView] = useState<Viewport>({ zoom: 1, pan: { x: 0, y: 0 } });
  const [kindF, setKindF] = useState<"all" | "project" | "mutual">("all");
  const [liveF, setLiveF] = useState<"all" | "live" | "idle">("all");
  const [q, setQ] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  // full per-circle job lists (members + shared-in + shared_with links) for the board
  const [details, setDetails] = useState<Record<string, CircleJob[]>>({});
  const [mergeSrc, setMergeSrc] = useState<string | null>(null);
  const [viewBackup, setViewBackup] = useState<Viewport | null>(null);
  const [needsFrame, setNeedsFrame] = useState(false); // set when a circle is dropped outside the view → fit to show it
  const [trayOpen, setTrayOpen] = useState(true);
  const [plusCorner, setPlusCorner] = useState<PlusCorner>("tl");
  // P1 (approved 2026-11-25): legend collapse · movable swarm-card · job-drag choreography
  // TODO item 4 (2026-11-28): legend starts COLLAPSED (ⓘ chip) — expand on demand.
  // Not persisted in saveSwarm, so every load begins closed.
  const [legendOpen, setLegendOpen] = useState(false);
  const [panelPos, setPanelPos] = useState<{ x: number; y: number } | null>(null);
  // which side of the hub the open panel sits on (frameOpen chooses it at open/page time)
  const [panelSide, setPanelSide] = useState<"left" | "right">("right");
  const [panelHidden, setPanelHidden] = useState(false);
  // P2 (approved 2026-11-25): 8-card pagination · ▦ folder view · A/B option toggle · ＋ no-go zone
  const [page, setPage] = useState(0);
  const [folder, setFolder] = useState(false);
  const [panelMode, setPanelMode] = useState<"A" | "B">("B");
  const [settleTick, setSettleTick] = useState(0); // 4a: re-run the settle pass (chevron toggle / boot)

  // ── drag state ───────────────────────────────────────────────────────
  const [dragJob, setDragJob] = useState<string | null>(null);
  const [dragFrom, setDragFrom] = useState<string | null>(null); // "__tray__" | circle name
  const [dragOver, setDragOver] = useState<string | null>(null); // circle name | "__plus__"
  const [livePos, setLivePos] = useState<string | null>(null); // circle being pointer-dragged
  const [liveXY, setLiveXY] = useState<{ x: number; y: number } | null>(null);
  // red ⇌ wires behind the break-links dialog (mock S.warnPairs)
  const [warnPairs, setWarnPairs] = useState<{ mut: string; proj: string }[] | null>(null);

  // ── surfaces ─────────────────────────────────────────────────────────
  const [gen, setGen] = useState<GenModal | null>(null);
  const [creating, setCreating] = useState<{ jobId: string | null } | null>(null);
  const [detailsFor, setDetailsFor] = useState<string | null>(null);
  const [undeliverFor, setUndeliverFor] = useState<string | null>(null);
  const [reportFor, setReportFor] = useState<string | null>(null);
  // P3 (item 1, approved 2026-11-25): rename — one code path (doRename), two entry
  // points (action-row dialog + details-modal twin). renameFor = open dialog target.
  const [renameFor, setRenameFor] = useState<string | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [mounted, setMounted] = useState(false);

  const canvasRef = useRef<HTMLDivElement>(null);
  const legendRef = useRef<HTMLDivElement>(null);
  const zoomctlRef = useRef<HTMLDivElement>(null);
  const [legendX, setLegendX] = useState(12);
  const toastSeq = useRef(0);
  const dragRef = useRef({ start: null as null | { px: number; py: number; x: number; y: number; name: string; moved: boolean } });
  const plusRef = useRef<HTMLDivElement | null>(null); // D1: ＋ hit-test target (cardAtPoint)
  const trayRef = useRef<HTMLElement | null>(null); // feed-line source when dragging from the tray

  // ── toasts ───────────────────────────────────────────────────────────
  const toast = useCallback((msg: string, o?: { ttl?: number; undo?: () => void; go?: { label: string; fn: () => void } }) => {
    const id = ++toastSeq.current;
    setToasts((t) => [...t, { id, msg, ttl: o?.ttl || 5200, undo: o?.undo, go: o?.go }]);
    const ttl = o?.ttl || 5200;
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), ttl);
  }, []);
  const dismissToast = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);

  // ── data derivation ──────────────────────────────────────────────────
  const liveMap = useMemo(() => {
    const m: Record<string, boolean> = {};
    for (const j of jobs) if (j.project && (j.status === "active" || j.status === "handoff")) m[j.project] = true;
    return m;
  }, [jobs]);

  const jobById = useMemo(() => {
    const m: Record<string, Job> = {};
    for (const j of jobs) m[j.id] = j;
    return m;
  }, [jobs]);

  const trayJobs = useMemo(() => jobs.filter((j) => !j.project), [jobs]);

  const circles: Circle[] = useMemo(
    () =>
      rows.map((p) => ({
        name: p.name,
        kind: p.kind,
        goal: p.goal,
        work_type_allow: p.work_type_allow,
        members: p.members,
        archived: p.archived, archived_by: p.archived_by, archived_at: p.archived_at,
        delivered: p.delivered, delivered_by: p.delivered_by, delivered_at: p.delivered_at,
        merged_into: p.merged_into,
        job_count: p.job_count, shared_in_count: p.shared_in_count,
        live: !!liveMap[p.name],
        x: 0, y: 0, r: circleRadius(p.job_count + p.shared_in_count),
      })),
    [rows, liveMap],
  );
  const circleByName = useMemo(() => {
    const m: Record<string, Circle> = {};
    for (const c of circles) m[c.name] = c;
    return m;
  }, [circles]);

  const boardCircles = useMemo(
    () =>
      circles
        .filter((c) => boardOf(c) === board)
        .sort((a, b) => a.name.localeCompare(b.name))
        .map((c, i) => {
          const p = pos[c.name] || defaultPos(i);
          return { ...c, x: p.x, y: p.y };
        }),
    [circles, board, pos],
  );

  // separation pass — push overlapping circles apart (stable: no-op when clear).
  // 4a — then push anything out of the ＋ no-go zone (mock layoutSettle order:
  // resolveCollisions → pushOutOfPlus → render). Event-driven: re-runs when the
  // placement data changes (drop / auto-arrange / reset / board switch) or on a
  // settle tick (chevron toggle / boot settle) — a pan/zoom alone never re-pushes
  // (the zone follows the view; the next settle enforces it).
  const placed = useMemo(() => {
    const list = boardCircles.map((c) => ({ name: c.name, x: c.x, y: c.y, r: c.r }));
    resolveCollisions(list);
    const cv = canvasRef.current?.getBoundingClientRect();
    if (cv && cv.width > 0 && cv.height > 0) {
      const topInset = (plusCorner === "tl" || plusCorner === "tr") && (mergeSrc || expanded) ? 64 : 18;
      pushOutOfPlus(list, screenToWorldRect(plusZoneScreen({ w: cv.width, h: cv.height }, plusCorner, topInset), view));
    }
    const m: Record<string, { x: number; y: number }> = {};
    for (const l of list) m[l.name] = { x: l.x, y: l.y };
    return m;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [boardCircles, settleTick]);

  // fetch each board circle's full job list (members + shared-in + shared_with) once
  // per board; reused by expand mode AND the ⇌ share wires.
  const boardKey = boardCircles.map((c) => c.name).join(",");
  useEffect(() => {
    let live = true;
    (async () => {
      const entries: [string, CircleJob[]][] = [];
      for (const c of boardCircles) {
        try { const d = await api.projectDetail(c.name); if (live) entries.push([c.name, d.jobs]); } catch { /* ignore */ }
      }
      if (!live || !entries.length) return;
      setDetails((prev) => { const n = { ...prev }; for (const [k, v] of entries) n[k] = v; return n; });
    })();
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [boardKey, rows]);

  // bucket -> consumer shared links (for the ⇌ wires)
  const links = useMemo(() => {
    const out: { mut: string; proj: string; n: number }[] = [];
    for (const m of boardCircles) {
      if (m.kind !== "mutual") continue;
      for (const j of details[m.name] || []) {
        for (const consumer of j.shared_with || []) {
          const cc = circleByName[consumer];
          if (!cc || boardOf(cc) !== board) continue;
          const ex = out.find((x) => x.mut === m.name && x.proj === consumer);
          if (ex) ex.n++; else out.push({ mut: m.name, proj: consumer, n: 1 });
        }
      }
    }
    return out;
  }, [boardCircles, details, circleByName, board]);

  // the expanded hub's job list (derived from details — no separate state)
  const expandedJobs = expanded ? (details[expanded] || null) : null;

  // ── viewport helpers ─────────────────────────────────────────────────
  const canvasSize = useCallback(() => {
    const r = canvasRef.current?.getBoundingClientRect();
    return { w: r?.width || 1200, h: r?.height || 800 };
  }, []);

  // ── content-bounds clamp: bubbles can never be zoomed/panned out of the board ──
  // (the mock "feels" contained because its content is compact + fitted; live content
  // is wider/taller, so we clamp pan to the content bbox explicitly — Figma-style)
  const contentBoundsRef = useRef<ContentBounds | null>(null);
  const openAnchorRef = useRef<{ x: number; y: number } | null>(null); // hub+panel union center (world) — zoom anchor while a bubble is open
  const setViewC = useCallback((updater: Viewport | ((v: Viewport) => Viewport)) => {
    setView((v) => {
      const next = typeof updater === "function" ? (updater as (v: Viewport) => Viewport)(v) : updater;
      const b = contentBoundsRef.current;
      return b ? clampPanToContent(next, b, canvasSize()) : next;
    });
  }, [canvasSize]);

  const doFit = useCallback((list?: { name: string; x: number; y: number; r: number }[]) => {
    // Fit the SETTLED (collision-separated) positions — the mockup's fitToCircles reads
    // the live pos[] (the rendered circles). Fitting the pre-separation spiral under-frames
    // the content once resolveCollisions has pushed circles apart (close→FIT came out 46%
    // vs the 41% the rendered content needs).
    // D2 (approved 2026-11-26): an explicit list may be passed — the board-switch path fits
    // the UNION of all boards' circles (one shared world); every other path fits the current board.
    const cs = list || boardCircles.map((c) => {
      const p = placed[c.name] || { x: c.x, y: c.y };
      return { name: c.name, x: p.x, y: p.y, r: c.r };
    });
    const v = fitToCircles(cs, canvasSize());
    if (v) setViewC(v);
  }, [boardCircles, placed, canvasSize, setViewC]);

  // wheel zoom — NATIVE non-passive listener. React attaches onWheel passively at the
  // root, so preventDefault is a no-op there: Ctrl+wheel then browser-zooms the entire
  // app ("whole UI scales") on top of the board zoom. The mock uses passive:false +
  // preventDefault (wheel over zoomctl/legend passes through) — matching it exactly.
  useEffect(() => {
    const el = canvasRef.current;
    if (!el) return;
    const canvas = el;
    function onWheel(e: WheelEvent) {
      const t = e.target as HTMLElement | null;
      if (t && typeof t.closest === "function" && (t.closest("#zoomctl") || t.closest("#legend"))) return;
      e.preventDefault();
      const r = canvas.getBoundingClientRect();
      setViewC((v) => {
        // while a bubble is open: zoom about the hub+panel center so the open content
        // stays framed on the board (the bubble never drifts out of view while zooming)
        const a = openAnchorRef.current;
        const ax = a ? v.pan.x + a.x * v.zoom : e.clientX - r.left;
        const ay = a ? v.pan.y + a.y * v.zoom : e.clientY - r.top;
        return zoomAt(v, v.zoom * (e.deltaY < 0 ? 1.12 : 1 / 1.12), ax, ay);
      });
    }
    canvas.addEventListener("wheel", onWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", onWheel);
  }, [setViewC]);

  // ── mount: load saved state + fit ────────────────────────────────────
  useEffect(() => {
    const s = loadSwarm();
    if (s.pos) setPos(s.pos);
    if (s.board) setBoard(s.board);
    if (s.trayOpen === false) setTrayOpen(false);
    if (s.plusCorner) setPlusCorner(s.plusCorner);
    if (s.panelMode) setPanelMode(s.panelMode);
    if (s.zoom && s.pan) setViewC({ zoom: s.zoom, pan: s.pan });
    setMounted(true);
  }, []);
  // Fit-on-load: the board's projects load ASYNC, so the old [mounted] effect raced the
  // fetch and usually no-op'd — leaving the board at 100% zoom with content already
  // overflowing the canvas (bottom circles off-screen before any zooming). Fit exactly
  // once, when the board first has circles.
  const fitDoneRef = useRef(false);
  useEffect(() => {
    if (fitDoneRef.current) return;
    if (!boardCircles.length) return;
    fitDoneRef.current = true;
    requestAnimationFrame(() => {
      doFit();
      // 4a boot settle (mock: layoutSettle(true) after the canvas has laid out) —
      // enforces the ＋ no-go zone on the restored/default layout once
      setSettleTick((t) => t + 1);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [boardCircles, doFit]);
  // auto-frame: a circle dropped outside the current view → fit the content so it's visible ("jump to it")
  useEffect(() => {
    if (needsFrame) {
      doFit();
      setNeedsFrame(false);
    }
  }, [needsFrame, doFit]);
  // item 5 — the legend slides RIGHT along the bottom when any circle overlaps it and
  // stops at the zoom bar (mock legendSlide, verbatim math); animated `left .25s ease`
  useEffect(() => {
    const el = legendRef.current, zc = zoomctlRef.current, cv = canvasRef.current;
    if (!el || !zc || !cv) return;
    const cs = { w: cv.clientWidth, h: cv.clientHeight };
    const legW = el.offsetWidth, legH = el.offsetHeight;
    const legY = cs.h - 12 - legH;
    const zoomLeft = cs.w - 12 - zc.offsetWidth;
    let x = 12;
    for (const c of boardCircles) {
      const p = placed[c.name];
      if (!p) continue;
      const sx = view.pan.x + p.x * view.zoom, sy = view.pan.y + p.y * view.zoom;
      const half = (c.r + 4) * view.zoom;
      const L = sx - half, R = sx + half, T = sy - half, B = sy + half;
      const overlaps = !(R < 12 || L > 12 + legW || B < legY || T > legY + legH);
      if (overlaps) x = Math.max(x, R + 10);
    }
    setLegendX(clamp(x, 12, Math.max(12, zoomLeft - legW - 10)));
  }, [view, placed, boardCircles, legendOpen]);
  useEffect(() => {
    saveSwarm({ board, pos, zoom: view.zoom, pan: view.pan, trayOpen, plusCorner, panelMode });
  }, [board, pos, view, trayOpen, plusCorner, panelMode]);

  // ── keyboard ─────────────────────────────────────────────────────────
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key !== "Escape") return;
      if (gen) { setGen(null); return; }
      if (creating) { setCreating(null); return; }
      if (undeliverFor) { setUndeliverFor(null); return; }
      if (detailsFor) { setDetailsFor(null); return; }
      if (reportFor) { setReportFor(null); return; }
      if (mergeSrc) { setMergeSrc(null); return; }
      if (expanded || sel) { closeExpanded(); }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gen, creating, undeliverFor, detailsFor, reportFor, mergeSrc, expanded, sel]);

  // ── board / view actions ─────────────────────────────────────────────
  function openHub(c: Circle) {
    if (c.delivered) {
      setSel(c.name); setExpanded(null);
      toast(`🔒 “${c.name}” is delivered — locked. Only reports and details.`);
      return;
    }
    if (!viewBackup) setViewBackup(view);
    setSel(c.name); setExpanded(c.name); setMergeSrc(null);
    setPanelPos(null); setPanelHidden(false);
    setPage(0); setFolder(false); // item 4: page state resets to 1 on each open (no surprises)
    if (!details[c.name]) {
      api.projectDetail(c.name).then((d) => setDetails((p) => ({ ...p, [c.name]: d.jobs }))).catch(() => {});
    }
    requestAnimationFrame(() => {
      const p0 = placed[c.name] || { x: c.x, y: c.y };
      const hub0 = { name: c.name, x: p0.x, y: p0.y, r: c.r };
      // open framing (2026-11-27): the card opens NEXT TO the bubble, on the free screen
      // side, with the bubble anchored where it was clicked (lib/swarm.ts frameOpen)
      const f = frameOpen(hub0, Math.max(c.job_count + c.shared_in_count, 1), canvasSize(), view);
      setPanelSide(f.side);
      setViewC(f.view);
    });
  }
  function closeExpanded() {
    setExpanded(null); setSel(null); setMergeSrc(null);
    setPanelPos(null); setPanelHidden(false);
    setPage(0); setFolder(false);
    // choreography (approved 2026-11-25): closing a bubble returns the view to FIT —
    // the same framing as the fit button — instead of the old 100%/origin snap.
    requestAnimationFrame(() => doFit());
    setViewBackup(null); // the merge flow (startMerge) keeps its own restore path
  }

  // item 2 — drag the swarm-card by its header (⠿ grip): world-space, clamped to the
  // board bounds; connectors re-route (they read the same cardL); reset on close.
  function onPanelHeadPointerDown(e: React.PointerEvent) {
    if ((e.target as HTMLElement).closest("button")) return;
    if (!expanded || !cardL) return;
    e.preventDefault();
    const sx = e.clientX, sy = e.clientY;
    const ox = panelPos ? panelPos.x : cardL.panel.px;
    const oy = panelPos ? panelPos.y : cardL.panel.py;
    const pw = cardL.panel.panelW, ph = cardL.panel.panelH;
    const zoom = view.zoom;
    let moved = false;
    const mv = (ev: PointerEvent) => {
      const dx = (ev.clientX - sx) / zoom, dy = (ev.clientY - sy) / zoom;
      if (!moved && Math.hypot(ev.clientX - sx, ev.clientY - sy) < 4) return; // click ≠ drag
      moved = true;
      setPanelPos({ x: clamp(ox + dx, 10, WORLD.w - pw - 10), y: clamp(oy + dy, 10, WORLD.h - ph - 10) });
    };
    const up = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", mv);
    window.addEventListener("pointerup", up);
  }

  function switchBoard(b: SwarmBoard) {
    setBoard(b); setExpanded(null); setSel(null); setMergeSrc(null);
    setPanelPos(null); setPanelHidden(false);
    setPage(0); setFolder(false);
    // D2: the world framing lands in the post-commit [board] effect below. The old
    // requestAnimationFrame(doFit) captured the PRE-switch render's circles (stale
    // closure) — each tab showed the board you were LEAVING's fit, and after a full
    // cycle the Active board sat at the sparse-board zoom ("bubbles fill the screen").
  }

  // D2 (approved 2026-11-26) — the three tabs are filters over ONE shared world (all
  // circles live in the same world space, one shared pos map), so switching tabs must
  // not re-frame it: fit the UNION of all boards' circles, computed fresh post-commit
  // (effects run with committed data — kills the stale closure). Every tab therefore
  // holds the identical framing, and an empty board (0 circles) keeps the world view
  // instead of jumping to the previous board's 100–200% fit. fitToCircles([]) → null,
  // so an all-empty world leaves the view untouched.
  const worldCircles = useCallback(() => {
    const out: { name: string; x: number; y: number; r: number }[] = [];
    for (const b of ["active", "archived", "delivered"] as SwarmBoard[]) {
      const list = circles
        .filter((c) => boardOf(c) === b)
        .sort((a, c2) => a.name.localeCompare(c2.name));
      list.forEach((c, i) => {
        // board-INDEPENDENT: the shared pos map is the settled world position of every
        // circle. `placed` is deliberately excluded — its ＋ no-go push-out is a per-board
        // view adjustment, and mixing it in made the "world" union depend on which tab was
        // current (active 35% vs archived/delivered 38% → framing wobbled across tabs).
        const p = pos[c.name] || defaultPos(i);
        out.push({ name: c.name, x: p.x, y: p.y, r: c.r });
      });
    }
    return out;
  }, [circles, pos]);
  const prevBoardRef = useRef<SwarmBoard | null>(null);
  useEffect(() => {
    if (prevBoardRef.current === null) { prevBoardRef.current = board; return; } // mount — the boot fit owns framing
    if (prevBoardRef.current === board) return;
    prevBoardRef.current = board;
    requestAnimationFrame(() => doFit(worldCircles()));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [board]);

  // ── deep link: ?project=<name> → open that bubble on load ──────────────
  // The report PDFs link the project title to the bubble (report.js); the app
  // resolves it here. Declared AFTER the [board] fit effect above on purpose:
  // when a board switch is needed both schedule rAFs and the LATER one wins —
  // openHub's framing must land last.
  // ?project= is a ONE-SHOT command, not persistent state: the moment it is
  // consumed (bubble opened, or the miss surfaced) it is stripped from the URL.
  // Otherwise it survives view switches — the swarm/board toggle UNMOUNTS
  // SwarmView, which resets this effect's one-shot guard — and re-forces the
  // bubble open (user-reported 2026-11-28); a reload would do the same.
  function clearProjectParam() {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (!url.searchParams.has("project")) return;
    url.searchParams.delete("project");
    // replaceState: no new history entry, no router navigation; preserve the
    // existing history.state (Next keeps its router state in there).
    window.history.replaceState(window.history.state, "", url.toString());
  }
  const deepLinkDone = useRef(false);
  const deepLinkName = useRef<string | null>(null);
  useEffect(() => {
    if (deepLinkDone.current) return;
    if (!fitDoneRef.current) return;          // boot fit must commit first
    if (!boardCircles.length) return;         // projects load async — wait for the board
    if (!deepLinkName.current) {
      const name = new URLSearchParams(window.location.search).get("project")?.trim();
      if (!name) return;                      // plain load — no deep link
      deepLinkName.current = name;
    }
    const c = circleByName[deepLinkName.current];
    if (!c) {
      deepLinkDone.current = true;
      clearProjectParam(); // consumed (miss) — don't leave it to re-fire on remount/reload
      toast(`📭 deep link: no project “${deepLinkName.current}” found`);
      return;
    }
    const b = boardOf(c);
    if (b !== board) { setBoard(b); return; } // [board] effect re-fits; this effect re-runs after
    deepLinkDone.current = true;
    openHub(c);
    clearProjectParam(); // consumed (hit) — URL clean again: close/switch/reload can't re-force it
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [boardCircles, circleByName, board]);

  // item 4b (mock set4b): A hides the ▦ button and closes an open folder view; B restores.
  // Persistence rides the saveSwarm effect (panelMode is a SwarmStored field).
  function set4bMode(v: "A" | "B") {
    setPanelMode(v);
    if (v === "A" && folder) setFolder(false);
  }

  // item 4 — pager: switch page, reset any user-dragged panel position (the mock's
  // prevBtn/nextBtn handlers verbatim: S.page±1 · S.folder=false · S.panelPos=null ·
  // renderPanel() · fitOpen()), then frame hub + the NEW page's panel.
  function gotoPage(np: number) {
    const hubC = expanded ? circleByName[expanded] : null;
    if (!hubC) return;
    const n = Math.max((details[expanded!] || []).length, 1);
    const pages = Math.max(1, Math.ceil(n / PAGE));
    const target = Math.min(Math.max(np, 0), pages - 1);
    if (target === page) return;
    setPage(target);
    setFolder(false);
    setPanelPos(null);
    requestAnimationFrame(() => {
      const p0 = placed[hubC.name] || { x: hubC.x, y: hubC.y };
      const hub0 = { name: hubC.name, x: p0.x, y: p0.y, r: hubC.r };
      // reframe hub + the NEW page's panel with the same adjacent-open framing (frameOpen)
      const f = frameOpen(hub0, n, canvasSize(), view, WORLD, target);
      setPanelSide(f.side);
      setViewC(f.view);
    });
  }

  function commitCircleMove(name: string, x: number, y: number, dropWorld: { x: number; y: number } | null) {
    setPos((p) => ({ ...p, [name]: { x, y } }));
    setLivePos(null); setLiveXY(null);
    // merge by drop: released on top of another same-kind active circle.
    // Suppressed while a swarm-card is open (2026-11-27): in the card-open view a move is a
    // move — dropping onto a neighbor must not pop the merge dialog; the separation pass
    // resolves the overlap (docs/swarm-v2.md merge flow). Explicit merge mode is untouched
    // (it closes the card on entry, so the two never coexist).
    if (dropWorld && !expanded) {
      const src = circleByName[name];
      const over = boardCircles.find(
        (c) => c.name !== name && c.kind === src.kind && c.delivered === false &&
          Math.hypot(dropWorld.x - placed[c.name].x, dropWorld.y - placed[c.name].y) <= c.r,
      );
      if (over) { requestMerge(src, over); return; }
    }
    // auto-frame: if the circle landed outside the current view, fit the content to show it
    const cr = canvasRef.current?.getBoundingClientRect();
    if (cr) {
      const sx = view.pan.x + x * view.zoom;
      const sy = view.pan.y + y * view.zoom;
      if (sx < 0 || sx > cr.width || sy < 0 || sy > cr.height) setNeedsFrame(true);
    }
  }

  // ── job drop routing (bucket / share / move) ─────────────────────────
  async function onDropJob(jobId: string, target: Circle, fromOverride?: string | null) {
    const j = jobById[jobId];
    // D1 pointer-drag transport: the drop handler closes over the pointerdown render
    // (dragFrom still null there), so the caller passes `from` explicitly.
    const from = fromOverride ?? dragFrom;
    endDrag();
    if (!j) return;
    if (target.delivered) { toast(`🔒 “${target.name}” is delivered — locked (no job changes)`); await refresh(); return; }

    const homeCircle = j.project ? circleByName[j.project] : null;
    if (target.kind === "mutual") {
      if (j.project === target.name) {
        // dropped back into its own bucket — if it came from a consuming project, un-share
        if (from && from !== "__tray__" && circleByName[from]?.kind === "project") {
          try {
            await api.unlinkJob(jobId, from);
            toast(`un-shared from “${circleByName[from].name}” — job stays in the bucket`);
          } catch { toast("not shared with that bubble — nothing changed"); }
        } else toast("already in this bucket — nothing changed");
        await refresh(); return;
      }
      // re-home into the bucket (a project job moving into a bucket)
      try { await api.moveJob(jobId, target.name); toast(`“${j.task.slice(0, 34)}” ⇌ bucketed in “${target.name}”`); }
      catch (e: any) { toast(String(e.message)); }
      await refresh(); return;
    }

    // ── project target ──
    if (j.project === target.name) { await refresh(); return; }
    if (homeCircle && homeCircle.kind === "mutual") { promptShareOrMove(j, target); return; }
    // tray or project -> project: plain re-file
    try { await api.moveJob(jobId, target.name); toast(`“${j.task.slice(0, 34)}” → filed into “${target.name}”`); }
    catch (e: any) { toast(String(e.message)); }
    await refresh();
  }

  function promptShareOrMove(j: Job, target: Circle) {
    const bucket = circleByName[j.project || ""] || { name: j.project || "?" };
    // shared_with only exists on the circle detail — look it up from the board's details
    const cj = (details[j.project || ""] || []).find((x) => x.job_id === j.id);
    const links = cj ? cj.shared_with || [] : [];
    const linkNames = links.map((n) => `“${n}”`).join(" · ");
    setGen({
      title: `share or move “${j.task.slice(0, 40)}…”?`,
      body: `It lives in the bucket <b>“${bucket.name}”</b>. <b>Share</b> keeps it in the bucket and links it to “${target.name}” (existing links stay intact). <b>Move</b> re-homes it to “${target.name}” — it leaves the bucket${links.length ? ` and <b>breaks its ${links.length} shared link(s)</b>` : ""}.`,
      kv: [
        ["job", j.task],
        ["home (bucket)", `“${bucket.name}”`],
        [links.length ? "shared with (MOVE breaks these)" : "shared with", links.length ? linkNames : "— none (moving is link-safe)"],
      ],
      extra: links.length ? (
        <div className="mb-3 rounded-lg border border-amber-500/45 bg-amber-500/7 p-3 text-[12px] leading-relaxed text-amber-200">
          ⚠ <b>MOVE BREAKS SHARED LINKS</b> — this job is used by {linkNames}. Move removes every one of those links. Share keeps it in the bucket and leaves them intact.
        </div>
      ) : undefined,
      actions: [
        { label: "cancel", fn: () => setGen(null) },
        {
          label: `⚠ move to “${target.name}”${links.length ? ` — breaks ${links.length} link(s)` : ""}`,
          cls: "go amber",
          fn: () => { setGen(null); if (links.length) promptMoveBreaksLinks(j, target); else doMove(j, target); },
        },
        {
          label: `⇌ share with “${target.name}”`,
          cls: "go",
          fn: async () => {
            setGen(null);
            try { await api.linkJob(j.id, target.name); toast(`⇌ shared — stays in the bucket, linked to “${target.name}”`); }
            catch (e: any) { toast(String(e.message)); }
            await refresh();
          },
        },
      ],
    });
  }

  function promptMoveBreaksLinks(j: Job, target: Circle) {
    const cj = (details[j.project || ""] || []).find((x) => x.job_id === j.id);
    const users = (cj ? cj.shared_with || [] : []).map((n) => circleByName[n]).filter(Boolean);
    // light the involved mutual↔project wires red behind the dialog
    setWarnPairs(j.project ? users.map((u) => ({ mut: j.project as string, proj: u!.name })) : null);
    setGen({
      title: `moving “${j.task.slice(0, 40)}…” will break ${users.length} shared link(s)`,
      body: `These circles are currently <b>using</b> this job (shared out of the bucket). Moving re-homes it to “${target.name}” and removes <b>every</b> link.`,
      kv: [["destination", `“${target.name}”`], ["links to remove", String(users.length)]],
      extra: (
        <div className="mb-3 rounded-lg border border-rose-500/40 bg-rose-500/6 p-3 text-[12px] leading-relaxed text-rose-200">
          {users.map((u) => <div key={u!.name}>● “{u!.name}” — using it now</div>)}
        </div>
      ),
      actions: [
        { label: "cancel", fn: () => { setGen(null); setWarnPairs(null); } },
        { label: "move anyway — break links", cls: "go red", fn: () => { setGen(null); setWarnPairs(null); doMove(j, target); } },
      ],
    });
  }
  async function doMove(j: Job, target: Circle) {
    try {
      await api.moveJob(j.id, target.name);
      toast(`“${j.task.slice(0, 34)}” moved to “${target.name}” — left the bucket`);
    } catch (e: any) { toast(String(e.message)); }
    await refresh();
  }

  // ── merge ────────────────────────────────────────────────────────────
  function startMerge(c: Circle) {
    if (c.delivered) { toast(`🔒 “${c.name}” is delivered — locked (no merges)`); return; }
    const targets = boardCircles.filter((x) => x.name !== c.name && x.kind === c.kind && !x.delivered);
    if (!targets.length) {
      toast(c.kind === "mutual" ? "no other mutual-swarm on the Active board (mutual → mutual only)" : "no other project on the Active board to merge into");
      return;
    }
    setMergeSrc(c.name); setExpanded(null); setSel(c.name);
    if (viewBackup) { setViewC(viewBackup); setViewBackup(null); }
  }
  function requestMerge(src: Circle, target: Circle) {
    if (!src || src.name === target.name) return;
    if (src.delivered) { toast(`🔒 “${src.name}” is delivered — locked (no merges)`); setMergeSrc(null); return; }
    const moving = boardCircles.filter((j) => j.name === src.name)[0];
    setGen({
      title: `merge “${src.name}” into “${target.name}”?`,
      body: `${src.kind === "mutual" ? "Bucket" : "Project"} “${src.name}” will be archived with a <b>merged-into “${target.name}”</b> record. Jobs stay filed where they are; shared links re-point to “${target.name}”. Fully undoable (unarchive + re-file).`,
      kv: [
        ["source", `“${src.name}” (${src.kind})`],
        ["target", `“${target.name}” (${target.kind})`],
        ["recorded by", `${me?.username || "you"} · ${nowLabel()}`],
      ],
      actions: [
        { label: "cancel", fn: () => { setGen(null); setMergeSrc(null); } },
        {
          label: "confirm merge", cls: "go amber",
          fn: async () => {
            setGen(null);
            try {
              await api.archiveProject(src.name, target.name);
              toast(`merged “${src.name}” → “${target.name}”`, { go: { label: "see record", fn: () => switchBoard("archived") } });
            } catch (e: any) { toast(String(e.message)); }
            setMergeSrc(null); setSel(null);
            await refresh();
          },
        },
      ],
    });
  }

  // ── board-state actions ──────────────────────────────────────────────
  function confirmArchive(c: Circle) {
    setGen({
      title: `archive “${c.name}”?`,
      body: "It leaves the current board and moves to the <b>Archived swarms</b> board. Jobs stay filed; goal, history, members and reports are preserved. You can unarchive anytime.",
      kv: [["circle", c.name], ["jobs", String(c.job_count + c.shared_in_count)], ["archived by", `${me?.username || "you"} · ${nowLabel()}`]],
      actions: [
        { label: "cancel", fn: () => setGen(null) },
        {
          label: "archive", cls: "go amber",
          fn: async () => {
            setGen(null);
            try {
              await api.archiveProject(c.name);
              toast(`“${c.name}” archived — on the Archived swarms board`, { go: { label: "open archived", fn: () => switchBoard("archived") } });
            } catch (e: any) { toast(String(e.message)); }
            setSel(null); setExpanded(null);
            await refresh();
          },
        },
      ],
    });
  }
  async function doUnarchive(c: Circle) {
    try {
      await api.unarchiveProject(c.name);
      toast(`“${c.name}” restored to the Active swarms board` + (c.merged_into ? ` (merged-into “${c.merged_into}” record kept)` : ""));
    } catch (e: any) { toast(String(e.message)); }
    setBoard("active"); setSel(null);
    await refresh();
  }
  function confirmDelete(c: Circle) {
    setGen({
      title: `permanently delete “${c.name}”?`,
      body: "Deleting removes the project and its records from Dokkaebi. The job cards it holds are <b>returned to the unsorted tray</b> (the work is kept); shared links pointing at it are removed; its archived reports are removed.",
      kv: [
        ["project", c.name],
        ["job cards (kept — returned to the tray)", String(c.job_count + c.shared_in_count)],
        ["deleted by", `${me?.username || "you"} · ${nowLabel()}`],
      ],
      extra: (
        <div className="mb-3 rounded-lg border border-rose-500/40 bg-rose-500/6 p-3 text-[12px] leading-relaxed text-rose-200">
          ⚠ <b>THIS CANNOT BE UNDONE</b> — “{c.name}” will be permanently deleted from Dokkaebi and there is no way to recover it.
        </div>
      ),
      actions: [
        { label: "cancel", fn: () => setGen(null) },
        {
          label: "yes — permanently delete (cannot be undone)", cls: "go red",
          fn: async () => {
            setGen(null);
            try {
              await api.deleteProject(c.name);
              toast(`“${c.name}” permanently deleted from Dokkaebi`);
            } catch (e: any) { toast(String(e.message)); }
            setSel(null); setExpanded(null);
            await refresh();
          },
        },
      ],
    });
  }
  function confirmDeliver(c: Circle) {
    const sharedIn = c.shared_in_count;
    setGen({
      title: `mark “${c.name}” as delivered?`,
      body: "Delivered means <b>a human</b> considers the project done (human-only). It moves to the <b>Delivered swarms</b> board as a <b>locked, read-only state</b>: 🔒 reports + details only (the bubble can still be repositioned). Shared bucket jobs are <b>copied in</b> (dashed ⇌ border); originals stay in their buckets.",
      kv: [["circle", c.name], ["jobs", String(c.job_count + c.shared_in_count)], ["shared jobs copied in (dashed ⇌)", String(sharedIn)], ["delivered by", `${me?.username || "you"} (human) · ${nowLabel()}`]],
      actions: [
        { label: "cancel", fn: () => setGen(null) },
        {
          label: "mark delivered", cls: "go green",
          fn: async () => {
            setGen(null);
            try {
              await api.deliverProject(c.name);
              toast(`“${c.name}” delivered — on the Delivered swarms board` + (sharedIn ? ` · ${sharedIn} shared job(s) copied in` : ""), { go: { label: "open delivered", fn: () => switchBoard("delivered") } });
            } catch (e: any) { toast(String(e.message)); }
            setSel(null); setExpanded(null);
            await refresh();
          },
        },
      ],
    });
  }
  function confirmUndeliver(c: Circle) {
    setUndeliverFor(c.name);
  }
  async function doUndeliver(c: Circle, reason: string) {
    try {
      await api.restoreProject(c.name, reason);
      toast(`“${c.name}” marked undelivered — back on the Active swarms board (reason recorded)`);
    } catch (e: any) { toast(String(e.message)); }
    setUndeliverFor(null); setBoard("active"); setSel(null);
    await refresh();
  }

  // ── circle pointer interaction (move · click-to-open · merge) ────────
  function onCirclePointerDown(e: React.PointerEvent, c: Circle) {
    if ((e.target as HTMLElement).closest("button,.jobCard")) return;
    if (expanded && expanded !== c.name && !c.delivered) { /* ghost — drop-only, no move */ return; }
    e.preventDefault();
    const start = { px: e.clientX, py: e.clientY, x: placed[c.name].x, y: placed[c.name].y, name: c.name, moved: false };
    dragRef.current.start = start;
    setLivePos(c.name);
    const move = (ev: PointerEvent) => {
      const s = dragRef.current.start; if (!s) return;
      const dx = ev.clientX - s.px, dy = ev.clientY - s.py;
      if (!s.moved && Math.hypot(dx, dy) < 6) return;
      s.moved = true;
      // grab-and-carry (mock parity): the circle moves by exactly the pointer delta,
      // preserving where it was grabbed. Unbounded — no WORLD clamp; the content-bounds
      // view clamp keeps everything in view instead.
      setLiveXY({ x: s.x + dx / view.zoom, y: s.y + dy / view.zoom });
    };
    const up = (ev: PointerEvent) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      const s = dragRef.current.start; dragRef.current.start = null;
      if (!s) return;
      const c2 = circleByName[s.name];
      if (s.moved) {
        const cr = canvasRef.current?.getBoundingClientRect();
        // pointer position (world) — used for the merge hit-test (mock parity)
        const wx = (ev.clientX - (cr?.left || 0) - view.pan.x) / view.zoom;
        const wy = (ev.clientY - (cr?.top || 0) - view.pan.y) / view.zoom;
        // new circle center (world) — grab-and-carry: start + pointer delta
        const nx = s.x + (ev.clientX - s.px) / view.zoom;
        const ny = s.y + (ev.clientY - s.py) / view.zoom;
        // merge mode: drop onto a valid target
        if (mergeSrc === s.name) {
          const target = boardCircles.find((x) => x.name !== s.name && x.kind === c2.kind && !x.delivered && Math.hypot(wx - placed[x.name].x, wy - placed[x.name].y) <= x.r);
          if (target) { requestMerge(c2, target); setLivePos(null); setLiveXY(null); return; }
          setMergeSrc(null); setLivePos(null); setLiveXY(null);
          toast("merge cancelled — drop onto a valid target to merge");
          return;
        }
        // normal move (or merge-by-drop)
        commitCircleMove(s.name, nx, ny, { x: wx, y: wy });
      } else {
        // a click, not a drag
        if (c2.delivered) { setSel(s.name); setExpanded(null); toast(`🔒 “${c2.name}” is delivered — locked`); return; }
        if (expanded === s.name && sel === s.name) { closeExpanded(); return; }
        openHub(c2);
      }
      setLivePos(null); setLiveXY(null);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  // ── job drag lifecycle (D1, 2026-11-26 — mockup pointer-drag, 1:1) ─────
  function beginJobDrag(jobId: string, from: string) {
    setDragJob(jobId); setDragFrom(from);
    // choreography (approved 2026-11-25): the open swarm-card steps out of the way while a
    // job card is dragged — the board is fully visible while aiming — and returns on
    // drop/cancel (mock panelHideForDrag / panelRestoreAfterDrag).
    if (expanded) setPanelHidden(true);
  }
  function endDrag() {
    setDragJob(null); setDragFrom(null); setDragOver(null);
    setPanelHidden(false);
  }
  function onDropPlus(jobId: string) {
    // drop on ＋ = create a new project with the job filed in — pre-fill the form from
    // the job (action → result cue; doCreate files creating.jobId into the new project)
    openCreate(jobId);
    endDrag();
  }

  // ── D1: pointer-drag transport (mockup beginJobDrag, index.html:1160-1210) ──
  // A tilted clone follows the cursor at +14/+10 while the source card sinks
  // (`.lift`); <6px press = click (job detail). Replaces HTML5 DnD (whose browser
  // ghost was the static screenshot the mockup's animation replaces).
  function cardAtPoint(cx: number, cy: number): string | null {
    const r = canvasRef.current?.getBoundingClientRect();
    if (r) {
      // screen → world (canvas-relative; world = (screen − pan) / zoom)
      const wx = (cx - r.left - view.pan.x) / view.zoom;
      const wy = (cy - r.top - view.pan.y) / view.zoom;
      let best: string | null = null;
      let bd = Infinity;
      for (const c of boardCircles) {
        const p = placed[c.name];
        if (!p) continue;
        const d = Math.hypot(wx - p.x, wy - p.y);
        if (d <= c.r + 6 && d < bd) { best = c.name; bd = d; }
      }
      if (best) return best;
    }
    const plusEl = plusRef.current;
    if (plusEl) {
      const pr = plusEl.getBoundingClientRect();
      if (cx >= pr.left && cx <= pr.right && cy >= pr.top && cy <= pr.bottom) return "__plus__";
    }
    return null;
  }

  function beginJobDragPointer(jobId: string, from: string, el: HTMLElement, e: React.PointerEvent, onOpen?: () => void) {
    e.preventDefault();
    beginJobDrag(jobId, from);
    const clone = el.cloneNode(true) as HTMLElement;
    clone.classList.add("dragging");
    clone.style.width = el.offsetWidth + "px"; // live has 3 card sizes — measure the source
    document.body.appendChild(clone);
    // NOTE: the source's `.lift` is STATE-DRIVEN (dragJob === card id → lift class in the
    // card's className, see the 3 card sites below) — NOT an imperative classList add:
    // JobCard is defined inside SwarmView, so every re-render (dragJob/dragOver set above)
    // remounts it with a fresh function identity and would silently drop an imperative class.
    clone.style.left = (e.clientX + 14) + "px";
    clone.style.top = (e.clientY + 10) + "px";
    const mv = (ev: PointerEvent) => {
      clone.style.left = (ev.clientX + 14) + "px";
      clone.style.top = (ev.clientY + 10) + "px";
      setDragOver(cardAtPoint(ev.clientX, ev.clientY));
    };
    const up = (ev: PointerEvent) => {
      window.removeEventListener("pointermove", mv);
      window.removeEventListener("pointerup", up);
      const t = cardAtPoint(ev.clientX, ev.clientY); // re-hit-test at the RELEASE position
      clone.remove(); // source `.lift` falls off with the dragJob state (className is render-driven)
      endDrag();
      if (Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) < 6) {
        onOpen?.(); // a click, not a drag — job detail (tray/panel) or no-op (chip)
        return;
      }
      if (t === null || t === from) return; // cancelled — nothing moves
      if (t === "__plus__") { onDropPlus(jobId); return; }
      const target = circleByName[t];
      if (target) onDropJob(jobId, target, from);
    };
    window.addEventListener("pointermove", mv);
    window.addEventListener("pointerup", up);
  }

  // ── filter visibility ────────────────────────────────────────────────
  function visible(c: Circle) {
    const okKind = kindF === "all" || kindF === c.kind;
    const okLive = liveF === "all" || (liveF === "live") === c.live;
    const okQ = !q.trim() || c.name.toLowerCase().includes(q.trim().toLowerCase());
    return okKind && okLive && okQ;
  }
  // search-to-frame
  useEffect(() => {
    const s = q.trim().toLowerCase();
    if (!s) return;
    const matches = boardCircles.filter((c) => c.name.toLowerCase().includes(s));
    if (!matches.length) return;
    const allIn = matches.every((c) => {
      const sx = view.pan.x + (placed[c.name]?.x ?? c.x - c.r) * view.zoom;
      const sy = view.pan.y + (placed[c.name]?.y ?? c.y - c.r) * view.zoom;
      const r = canvasRef.current?.getBoundingClientRect();
      return sx >= 0 && sy >= 0 && sx + c.r * 2 * view.zoom <= (r?.width || 1e9) && sy + c.r * 2 * view.zoom <= (r?.height || 1e9);
    });
    if (!allIn) {
      const v = fitToCircles(matches.map((c) => ({ name: c.name, x: placed[c.name]?.x ?? c.x, y: placed[c.name]?.y ?? c.y, r: c.r })), canvasSize());
      if (v) setViewC(v);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  // ── report drawer ────────────────────────────────────────────────────
  const [rpLevel, setRpLevel] = useState<ProjectLevel>("detailed"); // default: stakeholder level (short/medium no longer offered)
  const [rpRange, setRpRange] = useState<ProjectWindow | "custom">("1w");
  const [rpFrom, setRpFrom] = useState("");
  const [rpTo, setRpTo] = useState("");
  const [report, setReport] = useState<ProjectSummary | null>(null);
  const [archive, setArchive] = useState<{ summaries: any[] }>({ summaries: [] });
  const [genBusy, setGenBusy] = useState(false);
  // 🖨 print / PDF — the approved template (web/public/report) rendered in an
  // iframe; print() prints THAT document (A4, "Save as PDF"), not the app UI.
  const pdfRef = useRef<ReportPDFHandle>(null);
  const [pdfReady, setPdfReady] = useState(false);
  useEffect(() => { setPdfReady(false); }, [report?.id]); // new report → re-arm the button
  // Job deep-links: report markdown carries short ids (job·c968ad01); the app
  // links on full UUIDs (/job/[id]). Map every known job — a superset of the
  // project's own, so shared-in jobs in the record link too.
  const jobLinks = useMemo(() => {
    const m: Record<string, string> = {};
    for (const j of jobs) m[j.id.slice(0, 8)] = j.id;
    return m;
  }, [jobs]);

  function openReport(name: string) {
    setReportFor(name); setReport(null);
    api.summaries(name, 20).then((a) => setArchive(a)).catch(() => setArchive({ summaries: [] }));
  }
  async function genReport() {
    if (!reportFor) return;
    let window: ProjectWindow | undefined;
    let range: { from?: string; to?: string } | undefined;
    if (rpRange === "custom") {
      if (!rpFrom || !rpTo) { toast("pick a custom from + to (or a preset) first"); return; }
      range = { from: new Date(rpFrom).toISOString(), to: new Date(rpTo).toISOString() };
    } else {
      window = rpRange;
    }
    setGenBusy(true);
    try {
      const r = await api.summarize(reportFor, rpLevel, window, range);
      setReport(r);
      setArchive(await api.summaries(reportFor, 20));
      toast(`report archived — ${r.level} · ${r.window} · ${r.model}`);
    } catch (e: any) {
      toast(String(e.message));
    } finally {
      setGenBusy(false);
    }
  }

  // ── create form ──────────────────────────────────────────────────────
  const [cName, setCName] = useState("");
  const [cKind, setCKind] = useState<ProjectKind>("project");
  const [cGoal, setCGoal] = useState("");
  const [cTypes, setCTypes] = useState<Set<string>>(new Set());
  function openCreate(jobId: string | null) {
    const pre = jobId ? jobById[jobId] : null;
    setCName(pre ? pre.task : "");
    setCKind("project");
    setCGoal("");
    setCTypes(new Set());
    setCreating({ jobId });
  }
  async function doCreate() {
    const name = cName.trim();
    if (!name) { toast("name is required"); return; }
    const goal = cKind === "project" ? cGoal.trim() : undefined;
    if (cKind === "project" && !goal) { toast("goal is required for a project — or create it as a mutual-swarm (no goal)"); return; }
    try {
      await api.createProject({ name, kind: cKind, ...(goal ? { goal } : {}), work_type_allow: cTypes.size ? [...cTypes] : null });
      const pre = creating?.jobId ? jobById[creating.jobId] : null;
      if (pre) { try { await api.moveJob(pre.id, name); } catch { /* keep in tray */ } }
      toast(`created ${cKind} “${name}”${pre ? " — job filed into it" : ""}`);
      setCreating(null);
      await refresh();
    } catch (e: any) {
      toast(String(e.message));
    }
  }

  // ── details modal ────────────────────────────────────────────────────
  const [det, setDet] = useState<any | null>(null);
  function showDetails(name: string) {
    setDetailsFor(name);
    api.projectDetail(name).then(setDet).catch(() => setDet(null));
  }
  async function setGoal(name: string, goal: string) {
    try {
      await api.patchProject(name, { goal });
      toast("goal updated (history kept)");
      setDetailsFor(null); setDet(null);
      await refresh();
    } catch (e: any) { toast(String(e.message)); }
  }

  // ── P3 rename (item 1) — server cascades jobs/links + audit row (P3 server GREEN) ──
  async function doRename(oldName: string, newName: string) {
    const to = newName.trim();
    if (!to) { toast("name can't be blank"); return; }
    if (to === oldName) { setRenameFor(null); return; } // same name — no-op, no history row
    setRenaming(true);
    try {
      await api.patchProject(oldName, { name: to });
      // re-key every name-keyed surface so nothing points at the old name
      const rekey = <T,>(m: Record<string, T>): Record<string, T> => {
        if (!(oldName in m)) return m;
        const out: Record<string, T> = {};
        for (const k of Object.keys(m)) out[k === oldName ? to : k] = m[k];
        return out;
      };
      setPos((m) => rekey(m));
      setDetails((m) => rekey(m));
      setSel((s) => (s === oldName ? to : s));
      setExpanded((s) => (s === oldName ? to : s));
      setMergeSrc((s) => (s === oldName ? to : s));
      setDragFrom((s) => (s === oldName ? to : s));
      setDragOver((s) => (s === oldName ? to : s));
      setLivePos((s) => (s === oldName ? to : s));
      const wasDetailing = detailsFor === oldName; // modal stays open, re-keyed (twin entry)
      setDetailsFor((s) => (s === oldName ? to : s));
      setUndeliverFor((s) => (s === oldName ? to : s));
      setReportFor((s) => (s === oldName ? to : s));
      setWarnPairs((w) => (w ? w.map((p) => ({ ...p, mut: p.mut === oldName ? to : p.mut, proj: p.proj === oldName ? to : p.proj })) : w));
      toast(`renamed “${oldName}” → “${to}” (history kept)`);
      setRenameFor(null);
      await refresh();
      if (wasDetailing) api.projectDetail(to).then(setDet).catch(() => setDet(null));
    } catch (e: any) {
      toast(String(e.message)); // dialog stays open — a rejected rename is a retry cue, not a close
    } finally {
      setRenaming(false);
    }
  }

  // ── render ───────────────────────────────────────────────────────────
  const nActive = circles.filter((c) => boardOf(c) === "active").length;
  const nDel = circles.filter((c) => boardOf(c) === "delivered").length;
  const nArch = circles.filter((c) => boardOf(c) === "archived").length;
  const hub = expanded ? circleByName[expanded] : null;
  const hubXY = hub ? { x: livePos === hub.name && liveXY ? liveXY.x : placed[hub.name]?.x ?? hub.x, y: livePos === hub.name && liveXY ? liveXY.y : placed[hub.name]?.y ?? hub.y } : null;
  const cardL = hub && hubXY ? (() => {
    // item 4: the CURRENT page only — page 1 = exactly 8 cards (2×4), extras on 2+
    const L = cardLayout({ ...hub, x: hubXY.x, y: hubXY.y }, Math.max(hub.job_count + hub.shared_in_count, 1), WORLD, page, panelSide);
    // item 2: a user-dragged header position wins (mock panelLayout S.panelPos); cards follow
    if (panelPos) {
      const px = clamp(panelPos.x, 10, WORLD.w - L.panel.panelW - 10);
      const py = clamp(panelPos.y, 10, WORLD.h - L.panel.panelH - 10);
      const dx = px - L.panel.px, dy = py - L.panel.py;
      return { panel: { ...L.panel, px, py }, cards: L.cards.map((cc) => ({ x: cc.x + dx, y: cc.y + dy })) };
    }
    return L;
  })() : null;

  // board content bounds (all circles + open panel) + open-zoom-anchor — drive the
  // pan clamp and the “zooming while open stays on the bubble” behavior (latest-ref pattern)
  if (boardCircles.length) {
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const c of boardCircles) {
      const p = placed[c.name];
      if (!p) continue;
      minX = Math.min(minX, p.x - c.r); minY = Math.min(minY, p.y - c.r);
      maxX = Math.max(maxX, p.x + c.r); maxY = Math.max(maxY, p.y + c.r);
    }
    if (hub && hubXY && cardL) {
      minX = Math.min(minX, cardL.panel.px); minY = Math.min(minY, cardL.panel.py);
      maxX = Math.max(maxX, cardL.panel.px + cardL.panel.panelW);
      maxY = Math.max(maxY, cardL.panel.py + cardL.panel.panelH);
      openAnchorRef.current = {
        x: (Math.min(hubXY.x - hub.r, cardL.panel.px) + Math.max(hubXY.x + hub.r, cardL.panel.px + cardL.panel.panelW)) / 2,
        y: (Math.min(hubXY.y - hub.r, cardL.panel.py) + Math.max(hubXY.y + hub.r, cardL.panel.py + cardL.panel.panelH)) / 2,
      };
    } else {
      openAnchorRef.current = null;
    }
    if (Number.isFinite(minX)) contentBoundsRef.current = { minX, minY, maxX, maxY };
  } else {
    contentBoundsRef.current = null;
    openAnchorRef.current = null;
  }

  // wires
  function wires() {
    const parts: React.ReactNode[] = [];
    // mutual ⇌ share lines (bucket -> each consumer project)
    for (const lnk of links) {
      const m = placed[lnk.mut], p = placed[lnk.proj];
      if (!m || !p) continue;
      const dx = p.x - m.x, dy = p.y - m.y, d = Math.hypot(dx, dy) || 1, ux = dx / d, uy = dy / d;
      const mc = circleByName[lnk.mut], pc = circleByName[lnk.proj];
      const x1 = m.x + ux * (mc.r + 6), y1 = m.y + uy * (mc.r + 6), x2 = p.x - ux * (pc.r + 6), y2 = p.y - uy * (pc.r + 6);
      const mxq = (x1 + x2) / 2 - uy * Math.min(40, d * 0.12), myq = (y1 + y2) / 2 + ux * Math.min(40, d * 0.12);
      const hot = sel === lnk.mut || sel === lnk.proj || expanded === lnk.mut || expanded === lnk.proj;
      const warned = !!warnPairs?.some((p) => p.mut === lnk.mut && p.proj === lnk.proj);
      parts.push(
        <g key={lnk.mut + "_" + lnk.proj}>
          <path d={`M ${x1} ${y1} Q ${mxq} ${myq} ${x2} ${y2}`} fill="none" stroke={warned ? "rgba(248,113,113,.95)" : hot ? "rgba(196,181,253,.95)" : "rgba(167,139,250,.28)"} strokeWidth={warned ? 3 : hot ? 2.4 : 1.6} strokeDasharray={warned || hot ? "none" : "5 7"} />
          <circle cx={(x1 + x2) / 2} cy={(y1 + y2) / 2} r={warned ? 10 : hot ? 9 : 7} fill="rgba(13,13,18,.9)" stroke={warned ? "rgba(248,113,113,.9)" : "rgba(167,139,250,.6)"} />
          <text x={(x1 + x2) / 2} y={(y1 + y2) / 2 + 3.5} textAnchor="middle" fontSize={9.5} fill={warned ? "#fecaca" : hot ? "#ddd6fe" : "#9a8fd0"}>{lnk.n} shared</text>
        </g>,
      );
    }
    // streaming edges between live pairs (Concept A flavor)
    const live = boardCircles.filter((c) => c.live && visible(c));
    for (let i = 0; i < live.length; i++)
      for (let k = i + 1; k < live.length; k++) {
        const a = placed[live[i].name], b = placed[live[k].name];
        const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1, ux = dx / d, uy = dy / d;
        const x1 = a.x + ux * (live[i].r + 10), y1 = a.y + uy * (live[i].r + 10), x2 = b.x - ux * (live[k].r + 10), y2 = b.y - uy * (live[k].r + 10);
        parts.push(
          <g key={"s" + i + k}>
            <path d={`M ${x1} ${y1} L ${x2} ${y2}`} stroke="rgba(34,211,238,.2)" strokeWidth={1.5} />
            <path d={`M ${x1} ${y1} L ${x2} ${y2}`} stroke="url(#swarmStream)" strokeWidth={1.5} strokeDasharray="7 15" className="swarm-stream-dash" opacity={0.8} />
          </g>,
        );
      }
    // expand connectors (hub -> current page's cards) — off while the panel is
    // hidden (job drag) and in the folder view (mock drawWires guard)
    if (hub && hubXY && cardL && !panelHidden && !folder) {
      for (let ci = 0; ci < cardL.cards.length; ci++) {
        const cj = cardL.cards[ci];
        const dx = cj.x - hubXY.x, dy = cj.y - hubXY.y, d = Math.hypot(dx, dy) || 1, ux = dx / d, uy = dy / d;
        const x1 = hubXY.x + ux * (hub.r + 4), y1 = hubXY.y + uy * (hub.r + 4);
        const x2 = cj.x - ux * 140, y2 = cj.y - uy * 30;
        // key MUST be index-based: cards in the same grid column share an identical
        // cj.x, and key={"c"+cj.x} produced duplicate React keys -> orphaned SVG nodes
        // that survived close (I3/I5). Index is unique + stable while open.
        parts.push(<g key={"c" + ci}><path d={`M ${x1} ${y1} L ${x2} ${y2}`} stroke="rgba(34,211,238,.4)" strokeWidth={1.6} /><circle cx={x1} cy={y1} r={3} fill="#67e8f9" /></g>);
      }
    }
    return parts;
  }

  // ── drag feed line (mock #feed) — fixed screen-space overlay so it survives zoom/pan ──
  function feedLine() {
    if (!dragJob || !dragOver || dragOver === "__plus__" || !circleByName[dragOver]) return null;
    const cr = canvasRef.current?.getBoundingClientRect();
    const tp = placed[dragOver];
    if (!cr || !tp) return null;
    const tx = cr.left + view.pan.x + tp.x * view.zoom;
    const ty = cr.top + view.pan.y + tp.y * view.zoom;
    let sx: number | null = null;
    let sy: number | null = null;
    const homeName = dragFrom && dragFrom !== "__tray__" ? dragFrom : null;
    if (homeName && placed[homeName]) {
      sx = cr.left + view.pan.x + placed[homeName].x * view.zoom;
      sy = cr.top + view.pan.y + placed[homeName].y * view.zoom;
    }
    if (sx == null || sy == null) {
      const tr = trayRef.current?.getBoundingClientRect();
      if (tr) { sx = tr.right - 12; sy = tr.top + Math.min(tr.height / 2, 300); }
    }
    if (sx == null || sy == null) return null;
    const hot = circleByName[dragOver].kind === "mutual" || (homeName ? circleByName[homeName]?.kind === "mutual" : false);
    const stroke = hot ? "rgba(167,139,250,.6)" : "rgba(34,211,238,.55)";
    return (
      <svg className="pointer-events-none fixed inset-0 z-[15] h-screen w-screen" style={{ overflow: "visible" }}>
        <line x1={sx} y1={sy} x2={tx} y2={ty} stroke={stroke} strokeWidth={2} strokeDasharray="6 10" />
        <circle cx={tx} cy={ty} r={circleByName[dragOver].r * view.zoom + 8} fill="none" stroke={hot ? "rgba(167,139,250,.5)" : "rgba(34,211,238,.45)"} strokeWidth={1.5} />
        <text x={(sx + tx) / 2} y={(sy + ty) / 2 - 8} textAnchor="middle" fontSize={10.5} fill={hot ? "#c4b5fd" : "#67e8f9"}>{hot ? "⇌ share or move?" : "file"}</text>
      </svg>
    );
  }

  function boardActions(c: Circle) {
    const b = boardOf(c);
    const B = (a: string, label: string, warn?: boolean, danger?: boolean) => (
      <button
        data-act={a}
        onClick={(e) => { e.stopPropagation(); act(a, c); }}
        className={`rounded-md border px-2 py-0.5 text-[10.5px] transition-colors ${
          danger ? "border-rose-500/50 text-rose-300 hover:bg-rose-500/10"
          : warn ? "border-zinc-600 text-zinc-200 hover:border-amber-500/70 hover:text-amber-200"
          : "border-zinc-600 text-zinc-300 hover:border-cyan-400/60 hover:text-cyan-200"
        }`}
      >
        {label}
      </button>
    );
    if (b === "active")
      return (
        <>
          {B("details", "details")}
          {B("rename", "✎ rename")}
          {B("report", "report")}
          {c.kind === "project" && B("deliver", "✓ mark delivered")}
          {B("merge", "⇥ merge")}
          {B("archive", "archive", true)}
        </>
      );
    if (b === "delivered")
      return (
        <>
          {B("details", "details")}
          {B("report", "report")}
          {B("undeliver", "↩ mark undelivered", true)}
          <span className="mx-1 text-[10px] text-emerald-300/80">🔒 locked</span>
        </>
      );
    return (
      <>
        {B("details", "details")}
        {B("report", "report")}
        {B("unarchive", "unarchive")}
        {B("delete", "delete", false, true)}
        {c.merged_into && B("undomerge", "undo merge")}
      </>
    );
  }
  function act(a: string, c: Circle) {
    if (a === "details") showDetails(c.name);
    if (a === "rename") setRenameFor(c.name);
    if (a === "report") openReport(c.name);
    if (a === "archive") confirmArchive(c);
    if (a === "merge") startMerge(c);
    if (a === "unarchive") doUnarchive(c);
    if (a === "delete") confirmDelete(c);
    if (a === "undomerge") doUnarchive(c);
    if (a === "deliver") confirmDeliver(c);
    if (a === "undeliver") confirmUndeliver(c);
  }
  // ── job card renderer (tray / chip / review) ─────────────────────────
  // tray card — mock .cardMini: type | status dot · title · outcome (clamped) ·
  // agent | updated · N events | $cost
  function JobCard({ j, from, dim }: { j: Job; from: string; dim?: boolean }) {
    const meta = metaOf(j.work_type);
    const st = STATUS[j.status] || STATUS.paused;
    const nEvents = j.last_event?.seq ?? 0;
    return (
      <div
        onPointerDown={(e) => beginJobDragPointer(j.id, from, e.currentTarget, e, () => openJob(j.id))}
        className={`jobCard ${dragJob === j.id ? "lift" : ""} group cursor-grab select-none rounded-lg border border-zinc-800 bg-[#141419] p-2 active:cursor-grabbing group-hover:border-zinc-600`}
        style={{ opacity: dim ? 0.3 : 1, transition: "opacity .12s ease" }}
      >
        <div className="flex items-center justify-between text-[9.5px] font-semibold uppercase tracking-wide">
          <span style={{ color: toneOf(j.work_type) }}>{meta.icon} {meta.label}</span>
          <span className={`h-1.5 w-1.5 rounded-full ${st.dot}`} title={j.status} />
        </div>
        <div className="mt-1 text-[12px] leading-snug text-zinc-200">{j.task}</div>
        {j.outcome ? (
          <div
            className="mt-1 text-[10px] italic leading-snug text-gray-400"
            style={{ display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}
          >
            “{j.outcome}”
          </div>
        ) : null}
        <div className="mt-1 flex items-center justify-between text-[10px] text-zinc-500">
          <span>{j.agent?.name || "—"}</span>
          <span>{ago(j.updated_at)}</span>
        </div>
        <div className="mt-0.5 flex items-center justify-between text-[10px] text-zinc-500">
          <span>{nEvents ? `${nEvents} event${nEvents === 1 ? "" : "s"}` : "—"}</span>
          <span>${(j.cost_usd || 0).toFixed(2)}</span>
        </div>
      </div>
    );
  }
  function openJob(id: string) {
    window.open("/job/" + id, "_blank");
  }

  const hintActive = mergeSrc || expanded;
  const plusTopOffset = (plusCorner === "tl" || plusCorner === "tr") && hintActive;
  // job cards recede while a drag hovers a drop target (mock body.jobDim)
  const jobDim = !!dragJob && !!dragOver && dragOver !== "__plus__";

  return (
    <div className="flex h-full min-h-0 w-full flex-col bg-zinc-950 text-zinc-200">
      <style>{`
        /* item 3 — hover glow fades in (opacity lives in CSS so :hover can drive it) */
        .circle .glow{opacity:0;transition:opacity .18s ease}
        .circle:hover .glow{opacity:1}
      `}</style>
      {/* ── header ── */}
      <header className="flex flex-wrap items-center gap-3 border-b border-zinc-800 bg-zinc-925 px-4 py-2.5">
        <div className="mr-2">
          <div className="text-[14px] font-semibold">Swarm v2</div>
          <div className="text-[10.5px] text-zinc-500">click-to-open · share-or-move · delivered/archived boards · zoom</div>
        </div>
        <Seg
          items={[["active", "Active swarms", nActive], ["delivered", "Delivered swarms", nDel], ["archived", "Archived swarms", nArch]]}
          value={board}
          onChange={(v) => switchBoard(v as SwarmBoard)}
        />
        <Chips
          label="kind"
          items={[["all", "All"], ["project", "Projects"], ["mutual", "Mutuals ⇌"]]}
          value={kindF}
          onChange={(v) => setKindF(v as any)}
        />
        <Chips
          label="state"
          items={[["all", "Any state"], ["live", "Live ●"], ["idle", "Idle"]]}
          value={liveF}
          onChange={(v) => setLiveF(v as any)}
        />
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="search circles — view follows…"
          className="w-40 rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-1 text-[11.5px] outline-none focus:border-zinc-600"
        />
        <div className="ml-auto flex items-center gap-2">
          <button onClick={() => { setPos({}); requestAnimationFrame(() => doFit()); }} className="rounded-md border border-zinc-800 px-2.5 py-1 text-[11.5px] text-zinc-400 hover:text-zinc-200">reset layout</button>
        </div>
      </header>

      {/* ── hint bar ── */}
      {hintActive && (
        <div className="flex flex-wrap items-center gap-2 border-b border-amber-500/35 bg-amber-500/7 px-4 py-1.5 text-[12px] text-amber-200">
          {mergeSrc ? (
            <>
              ⇥ <b>{circleByName[mergeSrc]?.name}</b> is in <b>merge mode</b> — drop it onto one of: {(() => {
                const valid = boardCircles.filter((x) => x.name !== mergeSrc && boardOf(x) === "active" && x.kind === circleByName[mergeSrc]?.kind);
                return valid.length ? valid.map((v) => `“${v.name}”`).join(" · ") : `— (none: merge is ${circleByName[mergeSrc]?.kind}→${circleByName[mergeSrc]?.kind} only, active board)`;
              })()} · <button className="rounded border border-amber-500/50 px-1.5 text-[11px]" onClick={() => setMergeSrc(null)}>Esc — cancel</button>
            </>
          ) : (
            <>
              ⤢ <b>{circleByName[expanded!]?.name}</b> open — {(() => { const n = expandedJobs?.length ?? 0; const pages = Math.max(1, Math.ceil(Math.max(n, 1) / PAGE)); return `${n} jobs · ${pages} page(s) · page ${Math.min(page + 1, pages)}`; })()} · <span className="rounded border border-amber-500/50 px-1.5 text-[11px]">drag ⠿ header = move</span> · other circles are drop targets (re-file / share) · click the bubble, Esc, or empty canvas to close · <button className="rounded border border-amber-500/50 px-1.5 text-[11px]" onClick={closeExpanded}>Esc — close</button>
              {/* item 4b — A/B option toggle (mock abA/abB, default B): A = pager only · B = + folder view */}
              <span className="ml-2 flex items-center gap-1 text-[10.5px] text-amber-300/75" title="4b — panel option: A = pager only (extras page to 2+) · B = pager + inline folder view (▦)">4b:
                <button
                  className={`abBtn rounded border px-1.5 text-[10.5px] ${panelMode === "A" ? "border-amber-400/80 bg-amber-400/25 font-semibold text-amber-100" : "border-amber-500/40 text-amber-200/70 hover:border-amber-400 hover:text-amber-200"}`}
                  title="Example A — pager only: no folder button, extra jobs page to 2+"
                  onClick={() => set4bMode("A")}
                >A · pager only</button>
                <button
                  className={`abBtn rounded border px-1.5 text-[10.5px] ${panelMode === "B" ? "border-amber-400/80 bg-amber-400/25 font-semibold text-amber-100" : "border-amber-500/40 text-amber-200/70 hover:border-amber-400 hover:text-amber-200"}`}
                  title="Example B — pager + inline folder view (▦ all jobs)"
                  onClick={() => set4bMode("B")}
                >B · + folder view</button>
              </span>
            </>
          )}
        </div>
      )}

      <div className="flex min-h-0 flex-1">
        {/* ── tray ── */}
        <aside ref={trayRef} className={`flex flex-col border-r border-zinc-800 bg-zinc-925 transition-all ${trayOpen ? "w-56" : "w-11"}`}>
          <div className={`flex min-h-[52px] items-center justify-between gap-2 border-b border-zinc-800 px-3 ${trayOpen ? "" : "flex-col"}`}>
            {trayOpen && (
              <div className="min-w-0">
                <div className="text-[10px] font-semibold uppercase tracking-wide text-zinc-500">
                  Unsorted · {trayJobs.length}
                </div>
                <div className="truncate text-[10px] text-zinc-600">
                  drag jobs onto a circle to file
                </div>
              </div>
            )}
            <button
              onClick={() => setTrayOpen((o) => !o)}
              className="rounded border border-zinc-700 px-1.5 text-[11px] text-zinc-400 hover:text-zinc-200"
              title={trayOpen ? "collapse tray" : "expand tray"}
            >
              {trayOpen ? "→" : "←"}
            </button>
          </div>
          {trayOpen && (
            <div className="flex flex-1 flex-col gap-2 overflow-y-auto p-2.5">
              {trayJobs.map((j) => (
                <JobCard key={j.id} j={j} from="__tray__" dim={jobDim} />
              ))}
              {!trayJobs.length && (
                <div className="text-[10.5px] text-zinc-600">nothing unsorted — every job is filed or bucketed.</div>
              )}
            </div>
          )}
        </aside>

        {/* ── canvas ── */}
        <section className="relative min-w-0 flex-1">
          <div
            ref={canvasRef}
            onPointerDown={(e) => {
              if ((e.target as HTMLElement).closest(".circle,#zoomctl,.panel,.plus")) return;
              const start = { px: e.clientX, py: e.clientY, x: view.pan.x, y: view.pan.y, moved: false };
              const move = (ev: PointerEvent) => {
                const dx = ev.clientX - start.px, dy = ev.clientY - start.py;
                if (Math.abs(dx) > 3 || Math.abs(dy) > 3) start.moved = true;
                setViewC((v) => ({ ...v, pan: { x: start.x + dx, y: start.y + dy } }));
              };
              const up = (ev: PointerEvent) => {
                window.removeEventListener("pointermove", move);
                window.removeEventListener("pointerup", up);
                if (!start.moved) { if (expanded || sel) closeExpanded(); }
              };
              window.addEventListener("pointermove", move);
              window.addEventListener("pointerup", up);
            }}
            /* D3 (found 2026-11-26, mock parity #canvas): `relative` makes THIS div the
               containing block for the absolute world layer — without it the static
               overflow:hidden did NOT clip the world (its containing block was the
               positioned <section>), so any zoom/pan that pushed the world's extent past
               the canvas edge let it overhang the header/tray: wires painted over the UI
               AND the world layer blocked every click on the page (stuck UI). */
            className="relative h-full w-full overflow-hidden"
            style={{ background: "radial-gradient(circle, rgba(255,255,255,.045) 1px, transparent 1.4px) 0 0/26px 26px, #0b0b0f", cursor: "default" }}
          >
            <div className="absolute left-0 top-0" style={{ transform: `translate(${view.pan.x}px, ${view.pan.y}px) scale(${view.zoom})`, transformOrigin: "0 0" }}>
              {/* D3 (mock parity #wires): decorative only — never hit-testable, so it can
                  never block a click (panning starts on the canvas div itself, which the
                  pointerdown bubbles to). */}
              <svg width={WORLD.w} height={WORLD.h} className="pointer-events-none absolute left-0 top-0" style={{ overflow: "visible" }}>
                <defs>
                  <linearGradient id="swarmStream" x1="0%" y1="0%" x2="100%" y2="0%">
                    <stop offset="0%" stopColor="rgba(34,211,238,.9)" /><stop offset="100%" stopColor="rgba(167,139,250,.9)" />
                  </linearGradient>
                </defs>
                {wires()}
              </svg>

              {/* 4a — ＋ no-go zone cue (mock #noGo): the exclusion is SCREEN-anchored, so it is
                  drawn in world space at the current view and follows pan/zoom (mock positionNoGo).
                  Visible while a circle is being dragged, hidden at rest — the cue that the push
                  pass (in `placed`) will enforce on settle. */}
              {(() => {
                const cv = canvasRef.current?.getBoundingClientRect();
                if (!cv || cv.width === 0 || cv.height === 0) return null;
                const topInset = (plusCorner === "tl" || plusCorner === "tr") && hintActive ? 64 : 18;
                const zone = screenToWorldRect(plusZoneScreen({ w: cv.width, h: cv.height }, plusCorner, topInset), view);
                return (
                  <div
                    id="noGo"
                    className="pointer-events-none absolute rounded-[14px] border-[1.5px] border-dashed border-zinc-500/75"
                    style={{ left: zone.x, top: zone.y, width: zone.w, height: zone.h, opacity: livePos ? 1 : 0, transition: "opacity .2s ease" }}
                  >
                    <span className="absolute inset-0 flex items-center justify-center text-[9px] uppercase tracking-[0.08em] text-zinc-600">＋ zone</span>
                  </div>
                );
              })()}

              {/* circles */}
              {boardCircles.map((c) => {
                const p = livePos === c.name && liveXY ? liveXY : placed[c.name];
                const isHub = expanded === c.name;
                const ghost = expanded && !isHub;
                const isSel = sel === c.name;
                const b = boardOf(c);
                const vis = visible(c);
                const n = c.r * 2;
                const isMutual = c.kind === "mutual";
                const isDropHot = dragOver === c.name && !!dragJob;
                const isMergeSrc = mergeSrc === c.name;
                const isMergeTarget = !isMergeSrc && !!mergeSrc && b === "active" && c.kind === circleByName[mergeSrc]?.kind;

                // ── solid skin per state (mock .skin / .skinIn) ──
                let skinBg = isMutual ? "#a78bfa" : "#3f3f46";
                let skinOp = 1;
                let skinRing: string | null = null;
                if (isMergeSrc) skinBg = "#fbbf24";
                else if (isMergeTarget) { skinBg = "#fbbf24"; skinOp = 0.85; }
                else if (isDropHot) { skinBg = "#22d3ee"; skinRing = "0 0 0 6px rgba(34,211,238,.4), 0 0 28px rgba(34,211,238,.6)"; }
                else if (isSel) skinBg = "#22d3ee";
                else if (b === "delivered") skinBg = "#3f6249";
                else if (b === "archived") skinBg = "#52525b";
                if (ghost && dragJob && !skinRing) skinRing = "0 0 0 3px rgba(34,211,238,.25), 0 0 18px rgba(34,211,238,.18)";
                const skinInBg = isSel
                  ? "radial-gradient(circle at 38% 30%, #101c22, #0d1216 70%)"
                  : b === "delivered"
                  ? "radial-gradient(circle at 38% 30%, #131d15, #0f1410 72%)"
                  : b === "archived"
                  ? "#131316"
                  : isMutual
                  ? "radial-gradient(circle at 38% 30%, #1c1826, #110f16 72%)"
                  : "radial-gradient(circle at 38% 30%, #1b1b21, #101014 70%)";
                let circFilter: string | null = null;
                if (b === "archived") circFilter = "saturate(.45) brightness(.82)";
                if (b === "delivered") circFilter = "saturate(.9) brightness(.92)";
                if (isDropHot) circFilter = "drop-shadow(0 0 20px rgba(34,211,238,.65))";
                // ghost circles: 7% at rest, 60% as drop candidates during a job drag
                const circOpacity = !vis ? 0.05 : ghost ? (dragJob ? 0.6 : 0.07) : 1;
                // chip opacity while a job is hovered over a drop target (mock body.jobDim)
                const chipOp = jobDim ? (isDropHot ? 0.85 : 0.3) : 1;
                return (
                  <div
                    key={c.name}
                    onPointerDown={(e) => onCirclePointerDown(e, c)}
                    data-cname={c.name}
                    className={`circle absolute ${isMergeSrc ? "swarm-merge-pulse" : ""} ${!vis ? "pointer-events-none" : ""}`}
                    style={{
                      left: p.x - c.r, top: p.y - c.r, width: n, height: isMutual ? n * 0.82 : n,
                      zIndex: isHub ? 40 : isDropHot || isSel ? 30 : 10,
                      opacity: circOpacity, filter: circFilter || undefined, transition: "opacity .18s ease, filter .18s ease",
                    }}
                  >
                    {/* item 3 — hover glow: colour-matched OUTER box-shadow ring (mock .glow).
                        Outer shadows hug the edge at all sizes; a gradient ring inside the box
                        was fully covered by the opaque skin (proven in the mockup). */}
                    {!isSel && !isDropHot && !isMergeSrc && !isMergeTarget && (
                      <div
                        className={`glow pointer-events-none absolute inset-0 ${isMutual ? "rounded-[26%]" : "rounded-full"}`}
                        style={{
                          boxShadow: isMutual
                            ? "0 0 0 2.5px rgba(196,181,253,.68), 0 0 14px 5px rgba(196,181,253,.40), 0 0 30px 10px rgba(237,233,254,.22)"
                            : "0 0 0 2.5px rgba(161,161,170,.65), 0 0 14px 5px rgba(161,161,170,.38), 0 0 30px 10px rgba(212,212,216,.20)",
                        }}
                      />
                    )}
                    {/* skin — solid fill per state (mock .skin) */}
                    <div className={`absolute inset-0 ${isMutual ? "rounded-[26%]" : "rounded-full"}`} style={{ background: skinBg, opacity: skinOp, boxShadow: skinRing || undefined }} />
                    <div className={`absolute inset-[3px] ${isMutual ? "rounded-[24%]" : "rounded-full"}`} style={{ background: skinInBg }} />
                    {c.live && b === "active" && <div className="swarm-orbit pointer-events-none absolute -inset-1.5 rounded-full"><i className="absolute left-1/2 top-0 h-1.5 w-1.5 -translate-x-1/2 rounded-full bg-cyan-300 shadow-[0_0_10px_2px_rgba(34,211,238,.8)]" /></div>}

                    {/* face */}
                    <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-start px-3 pt-[12%] text-center">
                      <div className="flex flex-wrap items-center justify-center gap-1.5 text-[13px] font-semibold">
                        {c.name}
                        {c.live && b === "active" && <span className="rounded border border-cyan-400/50 bg-cyan-400/10 px-1 text-[8.5px] font-bold uppercase text-cyan-200">● live</span>}
                        {isMutual && <span className="rounded border border-violet-400/60 bg-violet-400/14 px-1 text-[8.5px] font-bold uppercase text-violet-200">⇌ mutual</span>}
                        {b === "archived" && <span className="rounded border border-zinc-600 bg-zinc-800 px-1 text-[8.5px] font-bold uppercase text-zinc-400">archived</span>}
                        {b === "delivered" && <span className="rounded border border-emerald-400/55 bg-emerald-400/10 px-1 text-[8.5px] font-bold uppercase text-emerald-200">🔒 delivered</span>}
                      </div>
                      <div className="mt-0.5 font-mono text-[10px] text-zinc-500">
                        {c.job_count + c.shared_in_count} job{(c.job_count + c.shared_in_count) === 1 ? "" : "s"}{c.work_type_allow ? ` · ${c.work_type_allow.join("/")}` : ""}
                      </div>

                      {/* action buttons — only when selected */}
                      {isSel && (
                        <div className="pointer-events-auto mt-2 flex flex-wrap justify-center gap-1">
                          {boardActions(c)}
                        </div>
                      )}

                      {/* compact job chips (when not selected/open) */}
                      {!isHub && !isSel && !expanded && (
                        <div className="pointer-events-auto mt-2 flex w-full flex-col gap-1">
                          {(details[c.name] || []).slice(0, isMutual ? 2 : 3).map((jj) => {
                            const f = jobById[jj.job_id];
                            const fromMutual = f?.copied_from || null;
                            const sharedInHere = !isMutual && !!jj.home && jj.home !== c.name;
                            const nLinks = (jj.shared_with || []).length;
                            return (
                            <div
                              key={jj.job_id}
                              onPointerDown={c.delivered ? undefined : (e) => beginJobDragPointer(jj.job_id, c.name, e.currentTarget, e)}
                              title={c.delivered ? "read-only — delivered (locked)" : undefined}
                              className={`jobCard ${dragJob === jj.job_id ? "lift" : ""} flex cursor-grab items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] active:cursor-grabbing ${
                                fromMutual ? "border-[1.5px] border-dashed border-violet-400/85 bg-violet-400/5"
                                : sharedInHere ? "border-violet-400/50 bg-zinc-950/80"
                                : "border-zinc-800 bg-zinc-950/80"
                              }`}
                              style={{ opacity: chipOp, transition: "opacity .12s ease" }}
                            >
                              <span style={{ color: toneOf(jj.work_type) }}>{metaOf(jj.work_type).icon}</span>
                              <span className="min-w-0 flex-1 truncate">{jj.task}</span>
                              {fromMutual ? (
                                <span className="shrink-0 rounded border border-violet-400/45 bg-violet-400/10 px-1 text-[9px] text-violet-300">⇌ from {fromMutual}</span>
                              ) : sharedInHere ? (
                                <span className="shrink-0 rounded border border-violet-400/45 bg-violet-400/10 px-1 text-[9px] text-violet-300">⇌ {jj.home}</span>
                              ) : nLinks > 0 ? (
                                <span className="shrink-0 rounded border border-violet-400/45 bg-violet-400/10 px-1 text-[9px] text-violet-300">⇌ {nLinks} link{nLinks === 1 ? "" : "s"}</span>
                              ) : null}
                              <span className={`h-1.5 w-1.5 rounded-full ${(STATUS[jj.status] || STATUS.paused).dot}`} />
                            </div>
                            );
                          })}
                          {(c.job_count + c.shared_in_count) > (isMutual ? 2 : 3) && (
                            <div className="text-center text-[10px] text-zinc-600">+{(c.job_count + c.shared_in_count) - (isMutual ? 2 : 3)} more… (click to open)</div>
                          )}
                        </div>
                      )}

                      {/* archived / delivered lines */}
                      {b === "archived" && (
                        <div className="mt-2 flex flex-wrap items-center justify-center gap-1.5 text-[10px] text-zinc-500">
                          by {c.archived_by || "—"} · {c.archived_at ? ago(c.archived_at) : ""}
                          {c.merged_into && <><span>merged into “{c.merged_into}”</span><button className="rounded border border-zinc-600 px-1.5 text-[10px] text-zinc-300 hover:border-amber-500 hover:text-amber-200" onClick={(e) => { e.stopPropagation(); doUnarchive(c); }}>undo merge</button></>}
                        </div>
                      )}
                      {b === "delivered" && <div className="mt-2 text-[10px] text-emerald-300/80">🔒 locked — delivered · un-deliver requires a reason</div>}
                    </div>
                  </div>
                );
              })}

              {/* expand panel */}
              {hub && hubXY && cardL && (
                /* stays MOUNTED while hidden (display:none) so an in-flight job-card drag
                   (D1 pointer-drag) keeps its source element for cleanup (`.lift` removal)
                   — a detached source would orphan the lift class */
                <div className="panel absolute z-50 rounded-xl border border-zinc-800 bg-zinc-950/92 p-3 backdrop-blur" style={{ left: cardL.panel.px, top: cardL.panel.py, width: cardL.panel.panelW, display: panelHidden ? "none" : undefined }}>
                  <div className="mb-2.5 flex select-none flex-wrap items-center gap-2" onPointerDown={onPanelHeadPointerDown}>
                    <span className="grip text-[13px] tracking-[-1px] text-zinc-500" title="drag to move this card" style={{ cursor: "move" }}>⠿</span>
                    <span className="text-[13px] font-medium">{hub.name}</span>
                    {/* item 4 — total + current page (mock pCount); folder state named when open (4b) */}
                    <span className="pCount text-[10.5px] text-zinc-500">{(() => {
                      const n = expandedJobs?.length ?? 0;
                      const pages = Math.max(1, Math.ceil(Math.max(n, 1) / PAGE));
                      return (folder ? `${n} jobs · folder view` : `${n} jobs · page ${Math.min(page + 1, pages)}/${pages}`);
                    })()} {hub.kind === "mutual" ? "· in this bucket (shared out where linked)" : "· in this project (shared-in jobs marked ⇌)"}</span>
                    <span className="ml-auto flex items-center gap-1.5">
                      {/* item 4 — pager ‹ n/m › (mock prevBtn/pager/nextBtn) */}
                      <button
                        className="pgPrev rounded-md border border-zinc-600 px-1.5 py-0.5 text-[11px] text-zinc-300 hover:text-zinc-100 disabled:opacity-40"
                        title="previous page"
                        disabled={page === 0}
                        onClick={() => gotoPage(page - 1)}
                      >‹</button>
                      <span className="pager min-w-[26px] text-center text-[10px] text-zinc-500">{Math.min(page + 1, Math.max(1, Math.ceil(Math.max(expandedJobs?.length ?? 0, 1) / PAGE)))}/{Math.max(1, Math.ceil(Math.max(expandedJobs?.length ?? 0, 1) / PAGE))}</span>
                      <button
                        className="pgNext rounded-md border border-zinc-600 px-1.5 py-0.5 text-[11px] text-zinc-300 hover:text-zinc-100 disabled:opacity-40"
                        title="next page"
                        disabled={page >= Math.max(1, Math.ceil(Math.max(expandedJobs?.length ?? 0, 1) / PAGE)) - 1}
                        onClick={() => gotoPage(page + 1)}
                      >›</button>
                      {/* item 4b — ▦ inline folder view (mode B only; A hides it, mock set4b) */}
                      {panelMode === "B" && (
                        <button
                          className="folderBtn rounded-md border border-zinc-600 px-2 py-0.5 text-[10.5px] text-zinc-300 hover:border-violet-400/60 hover:text-violet-200"
                          title={folder ? "back to the fan-out review grid" : "all jobs of this circle — board-style scan (drag-out is the fan view's job)"}
                          onClick={() => setFolder((f) => !f)}
                        >{folder ? "▦ fan view" : "▦ all jobs"}</button>
                      )}
                      <button className="rounded-md border border-zinc-600 px-2 py-0.5 text-[10.5px] text-zinc-300 hover:border-cyan-400/60 hover:text-cyan-200" onClick={() => openReport(hub.name)}>report</button>
                      <button className="rounded-md border border-zinc-600 px-2 py-0.5 text-[10.5px] text-zinc-300 hover:text-zinc-100" onClick={closeExpanded}>⤡ close</button>
                    </span>
                  </div>
                  <div className={`mb-2.5 border-l-2 pl-2 text-[11px] ${hub.kind === "mutual" ? "border-violet-400 text-zinc-400" : hub.goal ? "border-zinc-600 text-zinc-400" : "border-amber-500 text-amber-300"}`}>
                    {hub.kind === "mutual" ? "mutual-swarm — job bucket · no goal (bucket by design) · drag a job onto a project bubble to share or move" : hub.goal ? `goal · ${hub.goal}` : "no goal — goal is required for new projects (v2)"}
                  </div>
                  {/* review cards — mock .revCard: type | status(·awaiting human) · title ·
                      outcome · agent·model | repo · created | updated | events | ⇌ shared ·
                      tokens → tokens · $ · job·id — hint (shared-in / snapshot / re-file) */}
                  {folder ? (
                    // item 4b — inline folder view (mock fvList): a compact board-style scan of
                    // ALL the circle's jobs — status dot · task · ⇌ shared · agent · updated.
                    // Bounded + in-panel scroll so the world-space panel stays page-bounded.
                    <div className="fvList max-h-[380px] overflow-y-auto">
                      {(expandedJobs || []).map((cj) => {
                        const st = STATUS[cj.status] || STATUS.paused;
                        return (
                          <div
                            key={cj.job_id}
                            className="fvRow flex cursor-pointer items-center gap-2 border-b border-zinc-800/70 py-1.5 last:border-0 hover:bg-zinc-900/60"
                            title="click = job detail"
                            onClick={() => window.open("/job/" + cj.job_id, "_blank")}
                          >
                            <span className="w-4 flex-none text-center text-[11px]" style={{ color: toneOf(cj.work_type) }}>{metaOf(cj.work_type).icon}</span>
                            <span className="min-w-0 flex-1 truncate text-[11.5px] text-zinc-300">{cj.task}</span>
                            {cj.shared_with.length > 0 && (
                              <span className="flex-none rounded border border-violet-400/45 bg-violet-400/10 px-1 text-[9px] text-violet-300">⇌ ×{cj.shared_with.length}</span>
                            )}
                            <span className="flex-none whitespace-nowrap text-[9.5px] text-zinc-500">{jobById[cj.job_id]?.agent?.name || "—"} · {ago(cj.updated_at)}</span>
                            <span className={`h-2 w-2 flex-none rounded-full ${st.dot}`} title={cj.status} />
                          </div>
                        );
                      })}
                      {(!expandedJobs || !expandedJobs.length) && <div className="py-2 text-[11px] text-zinc-600">no jobs in this circle yet — drag one from the tray or another circle.</div>}
                    </div>
                  ) : (
                  // item 4 — the CURRENT page only: page 1 = exactly 8 cards (2×4); extras live on 2+
                  <div className="grid grid-cols-2 gap-2.5">
                    {(expandedJobs || []).slice(page * PAGE, page * PAGE + PAGE).map((cj) => {
                      const f = jobById[cj.job_id];
                      const meta = metaOf(cj.work_type);
                      const sharedInHere = hub.kind === "project" && !!cj.home && cj.home !== hub.name;
                      const warn = hub.work_type_allow && cj.work_type && !hub.work_type_allow.includes(cj.work_type);
                      const st = STATUS[cj.status] || STATUS.paused;
                      const fromMutual = f?.copied_from || null;
                      const nEvents = f?.last_event?.seq ?? 0;
                      const outcomeText = f?.outcome || f?.headline || null;
                      const hint = fromMutual
                        ? `⇌ snapshot — copied from mutual-swarm “${fromMutual}” at delivery`
                        : sharedInHere
                        ? "shared in · drag to its bucket to un-share"
                        : "drag onto any circle to re-file";
                      // Pinned card box (mock .revCard: height:158px overflow:hidden; live pin is 170 — one
                      // extra meta line) + 2-line task clamp: cardLayout/fitOpen frame the panel from
                      // ROWH=170 (lib/swarm.ts), so the rendered card MUST stay this exact height or the
                      // lower cards overflow the canvas and get clipped. Full text: hover title or click.
                      return (
                        <div
                          key={cj.job_id}
                          onPointerDown={hub.delivered ? undefined : (e) => beginJobDragPointer(cj.job_id, hub.name, e.currentTarget, e, () => window.open("/job/" + cj.job_id, "_blank"))}
                          className={`jobCard ${dragJob === cj.job_id ? "lift" : ""} flex h-[170px] cursor-grab flex-col overflow-hidden select-none rounded-lg border p-2.5 active:cursor-grabbing ${
                            fromMutual ? "border-[1.5px] border-dashed border-violet-400/85 bg-gradient-to-b from-violet-400/10 to-violet-400/[0.02]"
                            : sharedInHere ? "border-violet-400/55 bg-[#121218]"
                            : "border-zinc-800 bg-[#121218]"
                          }`}
                          style={{ opacity: jobDim ? 0.3 : 1, transition: "opacity .12s ease" }}
                        >
                          <div className="flex flex-none items-center justify-between gap-1.5 text-[9.5px] font-semibold uppercase tracking-wide">
                            <span style={{ color: toneOf(cj.work_type) }}>
                              {meta.icon} {meta.label}
                              {warn && <span className="ml-1 normal-case tracking-normal text-amber-300">⚠ outside filter</span>}
                            </span>
                            <span className={`flex items-center gap-1 ${st.text}`}>
                              {cj.status}
                              {cj.status === "handoff" && (
                                <span className="rounded border border-amber-400/50 bg-amber-400/10 px-1 text-[8.5px] font-bold normal-case tracking-wide text-amber-200">awaiting human</span>
                              )}
                            </span>
                          </div>
                          <div
                            className="mt-1 flex-none text-[12.5px] leading-snug text-zinc-200"
                            style={{ display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}
                            title={cj.task}
                          >
                            {cj.task}
                          </div>
                          {outcomeText ? (
                            <div
                              className="mt-1 flex-none text-[10px] italic leading-snug text-gray-400"
                              style={{ display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}
                            >
                              “{outcomeText}”
                            </div>
                          ) : null}
                          {/* meta block absorbs any overflow (flex-1 + min-h-0 + overflow-hidden) so the
                              tokens/footer line — pinned flex-none below — is never the part that clips */}
                          <div className="mt-1 min-h-0 flex-1 overflow-hidden">
                            <div className="flex flex-wrap gap-x-2 gap-y-0.5 text-[10px] text-zinc-500">
                              <span>{f?.agent?.name || "—"}{f?.agent?.model ? ` · ${f.agent.model}` : ""}</span>
                              {f?.repo ? <span>repo: {f.repo}</span> : null}
                            </div>
                            <div className="mt-0.5 flex flex-wrap gap-x-2 gap-y-0.5 text-[10px] text-zinc-500">
                              <span>{f ? `created ${ago(f.created_at)}` : "—"}</span>
                              <span>updated {ago(cj.updated_at)}</span>
                              {nEvents ? <span>{nEvents} events</span> : null}
                              {cj.shared_with.length > 0 && (
                                <span className="rounded border border-violet-400/45 bg-violet-400/10 px-1 text-[9px] text-violet-300">⇌ shared ×{cj.shared_with.length}</span>
                              )}
                            </div>
                          </div>
                          <div className="mt-1.5 flex-none border-t border-zinc-800 pt-1 text-[10px] leading-snug text-zinc-400">
                            {f ? (
                              // item 7-C — missing-data cue (mockup tokLine, 1:1): DB default 0 means
                              // "no data", not "calculated zero" — the cue says so; the title names both
                              // write paths (agent self-report + gateway proxy). Green when reported.
                              f.tokens_in > 0 || f.tokens_out > 0 ? (
                                <span style={{ color: "#86efac" }}>{fmtTok(f.tokens_in)} → {fmtTok(f.tokens_out)} tok · ${ (f.cost_usd || 0).toFixed(2)}</span>
                              ) : (
                                <span
                                  style={{ color: "#d6a35c" }}
                                  title="Tokens are written only by (a) the agent's job_status self-report, or (b) the Dokkaebi gateway proxy capturing provider usage. Neither path ran for this job — this is 'no data', not zero."
                                >
                                  tokens: not reported <i style={{ fontStyle: "normal", border: "1px solid rgba(214,163,92,.5)", borderRadius: 3, padding: "0 3px", fontSize: 9, marginLeft: 4, cursor: "help" }}>ⓘ</i>
                                </span>
                              )
                            ) : null}{" "}
                            job·{cj.job_id.slice(0, 8)} — {hint}
                          </div>
                        </div>
                      );
                    })}
                    {(!expandedJobs || !expandedJobs.length) && <div className="col-span-2 text-[11px] text-zinc-600">no jobs in this circle yet — drag one from the tray or another circle.</div>}
                  </div>
                  )}
                </div>
              )}
            </div>

            {/* drag feed line — fixed screen-space overlay (mock #feed) */}
            {feedLine()}

            {/* legend (item 5 — collapsable + slides right, stops at the zoom bar) */}
            <div
              id="legend"
              ref={legendRef}
              className={`absolute bottom-3 z-20 flex items-center rounded-lg border border-zinc-800 bg-zinc-950/85 text-[10px] leading-relaxed text-zinc-500 ${legendOpen ? "gap-2 px-2.5 py-1.5" : "px-1.5 py-1"}`}
              style={{ left: legendX, transition: "left .25s ease" }}
            >
              <button
                className="lgToggle flex h-5 w-5 flex-none items-center justify-center rounded border border-zinc-600 text-[11px] text-zinc-400 hover:border-zinc-400 hover:text-zinc-200"
                title={legendOpen ? "collapse legend" : "expand legend — ⓘ = legend collapsed"}
                onClick={() => setLegendOpen((o) => !o)}
              >
                {legendOpen ? "▾" : "ⓘ"}
              </button>
              {legendOpen && (
                <span className="lgBody whitespace-nowrap">
                  <b className="text-zinc-400">○</b> project · <b className="text-violet-300">▢ ⇌</b> mutual-swarm (bucket) · <b>＋</b> new (◄► corner)
                  <br />
                  hover = glow · click bubble = open · drag ⠿ = move card · drag empty = pan · wheel = zoom
                </span>
              )}
            </div>

            {/* zoom controls */}
            <div id="zoomctl" ref={zoomctlRef} className="absolute bottom-3 right-3 z-20 flex items-center gap-1 rounded-lg border border-zinc-800 bg-zinc-950/90 p-1.5">
              <button className="rounded border border-zinc-800 px-2 py-0.5 text-[11.5px] text-zinc-400 hover:text-zinc-200" onClick={() => setViewC((v) => { const cw = canvasRef.current?.clientWidth || 800, ch = canvasRef.current?.clientHeight || 600; const a = openAnchorRef.current; return zoomAt(v, v.zoom / 1.2, a ? v.pan.x + a.x * v.zoom : cw / 2, a ? v.pan.y + a.y * v.zoom : ch / 2); })}>−</button>
              <span className="min-w-[38px] text-center font-mono text-[10.5px] text-zinc-500">{Math.round(view.zoom * 100)}%</span>
              <button className="rounded border border-zinc-800 px-2 py-0.5 text-[11.5px] text-zinc-400 hover:text-zinc-200" onClick={() => setViewC((v) => { const cw = canvasRef.current?.clientWidth || 800, ch = canvasRef.current?.clientHeight || 600; const a = openAnchorRef.current; return zoomAt(v, v.zoom * 1.2, a ? v.pan.x + a.x * v.zoom : cw / 2, a ? v.pan.y + a.y * v.zoom : ch / 2); })}>＋</button>
              <button className="rounded border border-zinc-800 px-2 py-0.5 text-[11.5px] text-zinc-400 hover:text-zinc-200" onClick={() => doFit()}>fit</button>
              <button className="rounded border border-zinc-800 px-2 py-0.5 text-[11.5px] text-zinc-400 hover:text-zinc-200" title="100% / origin" onClick={() => setViewC({ zoom: 1, pan: { x: 0, y: 0 } })}>1:1</button>
              <button className="rounded border border-zinc-800 px-2 py-0.5 text-[11.5px] text-zinc-400 hover:text-zinc-200" onClick={() => { const list = boardCircles.map((c) => ({ name: c.name, x: placed[c.name].x, y: placed[c.name].y, r: c.r })); autoArrange(list); setPos(Object.fromEntries(list.map((c) => [c.name, { x: c.x, y: c.y }]))); requestAnimationFrame(() => doFit()); toast("auto-arranged (phyllotaxis settle)"); }}>auto-arrange</button>
            </div>
          </div>

          {/* ＋ new project — screen-anchored corner */}
          <div
            className="pointer-events-none absolute z-30 h-[74px] w-[74px] transition-all"
            style={
              plusCorner === "tl" ? { top: plusTopOffset ? 64 : 18, left: 18 }
              : plusCorner === "tr" ? { top: plusTopOffset ? 64 : 18, right: 18 }
              : plusCorner === "bl" ? { bottom: 18, left: 18 }
              : { bottom: 18, right: 18 }
            }
          >
            <div
              ref={plusRef}
              onClick={(e) => { if ((e.target as HTMLElement).closest(".plusChev")) return; openCreate(null); }}
              className={`plus pointer-events-auto relative flex h-full w-full cursor-pointer flex-col items-center justify-center gap-0.5 rounded-full border-2 border-dashed border-zinc-600 bg-zinc-950/78 text-zinc-400 transition-all hover:border-cyan-400 hover:text-cyan-200 ${dragOver === "__plus__" && dragJob ? "border-cyan-400 shadow-[0_0_0_6px_rgba(34,211,238,.2)]" : ""}`}
            >
              <span className="text-[17px] text-zinc-500">＋</span>
              <span className="text-[8.5px]">new project</span>
              {/* item 6 — chevron TL↔TR (points at the OTHER corner; bl/br removed 2026-11-25) */}
              <button
                className="plusChev pointer-events-auto absolute top-1/2 z-40 flex h-[22px] w-[22px] -translate-y-1/2 items-center justify-center rounded-full border border-zinc-600 bg-zinc-900 text-[11px] text-zinc-400 hover:border-cyan-400 hover:text-cyan-200"
                style={plusCorner === "tl" ? { right: -9 } : { left: -9 }}
                title={plusCorner === "tl" ? "move ＋ to top-right" : "move ＋ to top-left"}
                onClick={(e) => { e.stopPropagation(); setPlusCorner((c) => (c === "tl" ? "tr" : "tl")); setSettleTick((t) => t + 1); }}
              >
                {plusCorner === "tl" ? "►" : "◄"}
              </button>
            </div>
          </div>
        </section>
      </div>

      {/* ── report drawer ── */}
      {reportFor && (
        <aside className="fixed bottom-0 right-0 top-0 z-[60] flex w-[400px] flex-col border-l border-zinc-800 bg-zinc-950">
          <div className="flex items-center justify-between border-b border-zinc-800 p-3">
            <div>
              <div className="text-[13.5px] font-medium">Create project report</div>
              <div className="mt-0.5 text-[10.5px] text-zinc-500">for “{reportFor}” · human-only · append-only</div>
            </div>
            <button className="rounded border border-zinc-700 px-2 py-0.5 text-[11px] text-zinc-400 hover:text-zinc-200" onClick={() => { setReportFor(null); setReport(null); }}>✕ close</button>
          </div>
          <div className="flex-1 overflow-y-auto p-3.5">
            <div className="mb-4">
              <div className="mb-1.5 text-[9.5px] font-bold uppercase tracking-wide text-zinc-500">level</div>
              <div className="flex flex-wrap gap-1.5">
                {LEVELS.map((l) => (
                  <button key={l} className={`rounded-md border px-2.5 py-1 text-[11.5px] ${rpLevel === l ? "border-cyan-400/55 bg-cyan-400/8 text-cyan-100" : "border-zinc-800 text-zinc-400"}`} onClick={() => setRpLevel(l)}>{l}{l === "ludicrous" ? " (all)" : ""}</button>
                ))}
              </div>
            </div>
            <div className="mb-4">
              <div className="mb-1.5 text-[9.5px] font-bold uppercase tracking-wide text-zinc-500">date range — presets or custom</div>
              <div className="flex flex-wrap gap-1.5">
                {RANGES.map(([k, label]) => (
                  <button key={k} className={`rounded-md border px-2.5 py-1 text-[11.5px] ${rpRange === k ? "border-cyan-400/55 bg-cyan-400/8 text-cyan-100" : "border-zinc-800 text-zinc-400"}`} onClick={() => setRpRange(k)}>{label}</button>
                ))}
              </div>
              {rpRange === "custom" && (
                <div className="mt-2 flex gap-2">
                  <div className="flex-1"><label className="mb-1 block text-[9.5px] text-zinc-500">from</label><input type="datetime-local" value={rpFrom} onChange={(e) => setRpFrom(e.target.value)} className="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1.5 text-[11.5px] outline-none" /></div>
                  <div className="flex-1"><label className="mb-1 block text-[9.5px] text-zinc-500">to (≤ now)</label><input type="datetime-local" value={rpTo} onChange={(e) => setRpTo(e.target.value)} className="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1.5 text-[11.5px] outline-none" /></div>
                </div>
              )}
            </div>
            <button disabled={genBusy} onClick={genReport} className="rounded-lg bg-zinc-100 px-3.5 py-2 text-[12px] font-semibold text-zinc-950 hover:bg-white disabled:opacity-50">{genBusy ? "generating…" : "generate report"}</button>
            <div className="ml-2 self-align text-[10px] text-zinc-600">· archives (append-only) · exportable</div>

            {report && (
              <div className="mt-4">
                <div className="mb-2.5 rounded-lg border border-zinc-800 bg-zinc-900 p-2.5 text-[10.5px] leading-relaxed text-zinc-400">
                  <b className="text-zinc-300">{report.level}</b> · range <b className="text-zinc-300">{report.window}</b> · model <b className="text-zinc-300">{report.model}</b> · {report.job_count} job(s) · by <b className="text-zinc-300">{report.created_by}</b> · {ago(report.created_at)}
                </div>
                {/* The report IS the deliverable: live preview of the approved PDF
                    template (web/public/report) — print/PDF renders exactly this. */}
                <ReportPDF key={report.id} ref={pdfRef} report={report} project={reportFor} jobLinks={jobLinks} onReady={() => setPdfReady(true)} />
                <div className="mt-2 flex gap-1.5">
                  <button className="rounded-md border border-zinc-600 px-2 py-0.5 text-[10.5px] text-zinc-300 hover:border-cyan-400/60 hover:text-cyan-200" onClick={() => { dl(`report-${slug(reportFor)}-${report.level}.md`, report.markdown, "text/markdown"); toast("⬇ exported .md"); }}>⬇ .md</button>
                  <button className="rounded-md border border-zinc-600 px-2 py-0.5 text-[10.5px] text-zinc-300 hover:border-cyan-400/60 hover:text-cyan-200" onClick={() => { dl(`report-${slug(reportFor)}-${report.level}.json`, JSON.stringify({ name: reportFor, ...report }, null, 2), "application/json"); toast("⬇ exported .json"); }}>⬇ .json</button>
                  <button disabled={!pdfReady} title={pdfReady ? "Print the report (A4) — or Save as PDF" : "rendering…"} className="rounded-md border border-zinc-600 px-2 py-0.5 text-[10.5px] text-zinc-300 hover:border-cyan-400/60 hover:text-cyan-200 disabled:cursor-not-allowed disabled:opacity-45" onClick={() => pdfRef.current?.print()}>🖨 print / PDF</button>
                </div>
              </div>
            )}

            <div className="mt-5">
              <div className="mb-1.5 text-[9.5px] font-bold uppercase tracking-wide text-zinc-500">past reports ({archive.summaries.length}) — append-only</div>
              {archive.summaries.slice(0, 6).map((s) => (
                <div key={s.id} className="mb-1.5 flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-900 p-2 text-[11px]">
                  <div className="min-w-0 flex-1">
                    <b className="text-zinc-300">{s.level}</b> · {s.window} · {s.model}
                    <div className="text-[10px] text-zinc-600">{ago(s.created_at)} · by {s.created_by} · {s.job_count} job(s)</div>
                  </div>
                  <button className="rounded border border-zinc-600 px-1.5 text-[10px] text-zinc-400 hover:text-zinc-200" onClick={async () => { try { setReport(await api.summaryGet(reportFor, s.id)); } catch (e: any) { toast(String(e.message)); } }}>load</button>
                  <button className="rounded border border-zinc-600 px-1.5 text-[10px] text-zinc-400 hover:text-zinc-200" onClick={async () => { try { const f = await api.summaryGet(reportFor, s.id); dl(`report-${s.level}.md`, f.markdown, "text/markdown"); toast("⬇ exported .md"); } catch (e: any) { toast(String(e.message)); } }}>.md</button>
                </div>
              ))}
              {!archive.summaries.length && <div className="text-[11px] text-zinc-600">no reports yet.</div>}
            </div>
          </div>
        </aside>
      )}

      {/* ── generic modal ── */}
      {gen && (
        <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/62" onClick={() => setGen(null)}>
          <div className="max-h-[88vh] w-[min(480px,92vw)] overflow-y-auto rounded-xl border border-zinc-700 bg-zinc-950 p-5 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <h3 className="mb-2 text-[14.5px] font-medium">{gen.title}</h3>
            {gen.body && <div className="mb-3 text-[12.5px] leading-relaxed text-zinc-400" dangerouslySetInnerHTML={{ __html: gen.body as string }} />}
            {gen.kv && (
              <div className="mb-3 rounded-lg border border-zinc-800 bg-zinc-900 p-2.5 text-[11.5px] leading-relaxed text-zinc-400">
                {gen.kv.map(([k, v]) => <div key={k}><b className="text-zinc-200">{k}</b> — {v}</div>)}
              </div>
            )}
            {gen.extra}
            <div className="mt-3 flex justify-end gap-2">
              {gen.actions.map((a, i) => (
                <button
                  key={i}
                  disabled={a.disabled}
                  onClick={a.fn}
                  className={`rounded-lg border px-3 py-1.5 text-[12px] ${
                    a.cls?.includes("go")
                      ? a.cls?.includes("red") ? "border-rose-400 bg-rose-400 font-semibold text-rose-950"
                      : a.cls?.includes("amber") ? "border-amber-400 bg-amber-400 font-semibold text-amber-950"
                      : a.cls?.includes("green") ? "border-emerald-400 bg-emerald-400 font-semibold text-emerald-950"
                      : "bg-zinc-100 font-semibold text-zinc-950 hover:bg-white"
                      : "border-zinc-700 text-zinc-400 hover:text-zinc-200"
                  } disabled:cursor-not-allowed disabled:opacity-45`}
                >
                  {a.label}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ── create modal ── */}
      {creating && (
        <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/62" onClick={() => setCreating(null)}>
          <div className="w-[min(480px,92vw)] rounded-xl border border-zinc-700 bg-zinc-950 p-5 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <h3 className="mb-2 text-[14.5px] font-medium">create new project-swarm</h3>
            <p className="mb-3 text-[12px] leading-relaxed text-zinc-500">Goal is <b className="text-zinc-300">required</b> for projects (human-set endstate). A <b className="text-zinc-300">mutual-swarm</b> is a job bucket and has no goal.</p>
            <div className="mb-3">
              <div className="mb-1 text-[9.5px] font-bold uppercase tracking-wide text-zinc-500">name (required)</div>
              <input value={cName} onChange={(e) => setCName(e.target.value)} placeholder="e.g. Hotdog Price Watch" className="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-2 text-[12px] outline-none" />
            </div>
            <div className="mb-3">
              <div className="mb-1 text-[9.5px] font-bold uppercase tracking-wide text-zinc-500">kind</div>
              <div className="flex gap-1.5">
                <button className={`rounded-md border px-2.5 py-1 text-[11.5px] ${cKind === "project" ? "border-cyan-400/55 bg-cyan-400/8 text-cyan-100" : "border-zinc-800 text-zinc-400"}`} onClick={() => setCKind("project")}>project (goal required)</button>
                <button className={`rounded-md border px-2.5 py-1 text-[11.5px] ${cKind === "mutual" ? "border-violet-400/55 bg-violet-400/10 text-violet-100" : "border-zinc-800 text-zinc-400"}`} onClick={() => setCKind("mutual")}>mutual-swarm ⇌ (no goal)</button>
              </div>
            </div>
            {cKind === "project" && (
              <div className="mb-3">
                <div className="mb-1 text-[9.5px] font-bold uppercase tracking-wide text-zinc-500">goal / endstate (required, human-set)</div>
                <textarea value={cGoal} onChange={(e) => setCGoal(e.target.value)} rows={2} placeholder="e.g. Deliver an .xlsx with the Costco hotdog price, validated twice" className="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-2 text-[12px] outline-none" />
              </div>
            )}
            <div className="mb-4">
              <div className="mb-1 text-[9.5px] font-bold uppercase tracking-wide text-zinc-500">acceptable work types (none = all)</div>
              <div className="flex flex-wrap gap-1.5">
                {WORK_TYPES.map((t) => (
                  <button key={t} className={`rounded-md border px-2 py-0.5 text-[11px] ${cTypes.has(t) ? "border-cyan-400/55 bg-cyan-400/8 text-cyan-100" : "border-zinc-800 text-zinc-400"}`} onClick={() => { const s = new Set(cTypes); if (s.has(t)) s.delete(t); else s.add(t); setCTypes(s); }}>{t}</button>
                ))}
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button className="rounded-lg border border-zinc-700 px-3 py-1.5 text-[12px] text-zinc-400 hover:text-zinc-200" onClick={() => setCreating(null)}>cancel</button>
              <button className="rounded-lg bg-zinc-100 px-3 py-1.5 text-[12px] font-semibold text-zinc-950 hover:bg-white" onClick={doCreate}>create</button>
            </div>
          </div>
        </div>
      )}

      {/* ── details modal ── */}
      {detailsFor && (
        <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/62" onClick={() => { setDetailsFor(null); setDet(null); }}>
          <div className="detModal max-h-[88vh] w-[min(500px,92vw)] overflow-y-auto rounded-xl border border-zinc-700 bg-zinc-950 p-5 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <h3 className="mb-3 text-[14.5px] font-medium">{detailsFor} — details</h3>
            {/* item 1 twin — same doRename code path, second entry point; above goal, works for mutuals too */}
            <div className="nameEditRow mb-3">
              <div className="mb-1 text-[10px] font-bold uppercase tracking-wide text-zinc-600">rename (audit kept)</div>
              <NameEdit current={detailsFor} busy={renaming} onSave={(v) => doRename(detailsFor, v)} />
            </div>
            {det ? (
              <div className="space-y-3 text-[12px]">
                <Row k="kind" v={det.kind === "mutual" ? "mutual-swarm ⇌ (job bucket)" : "project"} />
                {det.kind !== "mutual" && (
                  <>
                    <Row k="goal (human-set endstate)" v={det.goal || "— none (grandfathered; required for new) —"} />
                    {det.goal_history?.length > 0 && <Row k="goal history" v={det.goal_history.map((g: any, i: number) => `v${i + 1} “${g.text}” (${g.set_by}, ${g.set_at ? ago(g.set_at) : ""})`).join(" · ")} />}
                    <div>
                      <div className="mb-1 text-[10px] font-bold uppercase tracking-wide text-zinc-600">replace goal (never clear)</div>
                      <GoalEdit current={det.goal || ""} onSave={(v) => setGoal(detailsFor, v)} />
                    </div>
                  </>
                )}
                <Row k="acceptable work types" v={det.work_type_allow?.join(" · ") || "all types"} />
                <Row k="members" v={det.members?.map((m: Member) => `${m.username} (${m.role})`).join(" · ") || "—"} />
                {det.undelivered_reason && <Row k="undelivered (reopened)" v={`${det.undelivered_by || ""} ${det.undelivered_at ? ago(det.undelivered_at) : ""} — ${det.undelivered_reason}`} />}
                {det.merged_into && <Row k="merged into (audit)" v={`“${det.merged_into}” ${det.merged_by ? "by " + det.merged_by : ""}`} />}
              </div>
            ) : (
              <div className="text-[12px] text-zinc-500">loading…</div>
            )}
            <div className="mt-4 flex justify-end">
              <button className="rounded-lg border border-zinc-700 px-3 py-1.5 text-[12px] text-zinc-400 hover:text-zinc-200" onClick={() => { setDetailsFor(null); setDet(null); }}>close</button>
            </div>
          </div>
        </div>
      )}

      {/* ── P3 rename dialog (item 1 — mockup openRename, ported 1:1) ── */}
      {renameFor && circleByName[renameFor] && (
        <RenameDialog
          name={renameFor}
          kind={circleByName[renameFor].kind}
          jobCount={circleByName[renameFor].job_count}
          busy={renaming}
          onCancel={() => setRenameFor(null)}
          onCommit={(v) => doRename(renameFor, v)}
        />
      )}

      {/* ── undeliver modal (reason required) ── */}
      {undeliverFor && (
        <UndeliverModal
          name={undeliverFor}
          onCancel={() => setUndeliverFor(null)}
          onSubmit={(reason) => doUndeliver(circleByName[undeliverFor], reason)}
        />
      )}

      {/* ── toasts (docked above the bottom-right controls, cascade up) ── */}
      <div className="fixed bottom-16 right-4 z-[80] flex flex-col items-end gap-2">
        {toasts.map((t) => (
          <div key={t.id} className="flex max-w-[440px] items-center gap-2.5 rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-[12px] shadow-xl">
            <span className="min-w-0">{t.msg}</span>
            {t.go && <button className="shrink-0 rounded border border-zinc-600 px-2 py-0.5 text-[11px] text-zinc-400 hover:text-zinc-200" onClick={() => { t.go!.fn(); dismissToast(t.id); }}>{t.go.label}</button>}
            {t.undo && <button className="shrink-0 rounded border border-amber-400 px-2 py-0.5 text-[11px] font-semibold text-amber-200 hover:bg-amber-400/10" onClick={() => { t.undo!(); dismissToast(t.id); }}>UNDO</button>}
            <button className="shrink-0 rounded border border-zinc-700 px-1.5 text-[11px] text-zinc-500 hover:text-zinc-200" onClick={() => dismissToast(t.id)}>✕</button>
          </div>
        ))}
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
function Seg({ items, value, onChange }: { items: [string, string, number?][]; value: string; onChange: (v: string) => void }) {
  return (
    <div className="flex overflow-hidden rounded-lg border border-zinc-700">
      {items.map(([k, label, n]) => (
        <button key={k} className={`px-3 py-1.5 text-[12px] ${value === k ? "bg-zinc-100 font-semibold text-zinc-950" : "bg-zinc-900 text-zinc-400 hover:text-zinc-200"}`} onClick={() => onChange(k)}>{label}{typeof n === "number" ? <span className="ml-1 text-[10px] opacity-60">{n}</span> : null}</button>
      ))}
    </div>
  );
}
function Chips({ label, items, value, onChange }: { label: string; items: [string, string][]; value: string; onChange: (v: string) => void }) {
  return (
    <div className="flex items-center gap-1.5">
      <span className="text-[9px] uppercase tracking-wide text-zinc-600">{label}</span>
      {items.map(([k, l]) => (
        <button key={k} className={`rounded-md border px-2 py-1 text-[11.5px] ${value === k ? "border-cyan-400/55 bg-cyan-400/8 text-cyan-100" : "border-zinc-800 text-zinc-400 hover:text-zinc-200"}`} onClick={() => onChange(k)}>{l}</button>
      ))}
    </div>
  );
}
function Row({ k, v }: { k: string; v: string }) {
  return (
    <div>
      <div className="text-[10px] font-bold uppercase tracking-wide text-zinc-600">{k}</div>
      <div className="mt-0.5 text-zinc-300">{v}</div>
    </div>
  );
}
function GoalEdit({ current, onSave }: { current: string; onSave: (v: string) => void }) {
  const [v, setV] = useState(current);
  return (
    <div className="flex gap-1.5">
      <input value={v} onChange={(e) => setV(e.target.value)} className="flex-1 rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1.5 text-[12px] outline-none" />
      <button disabled={!v.trim()} onClick={() => onSave(v.trim())} className="rounded-lg bg-zinc-100 px-3 py-1.5 text-[12px] font-semibold text-zinc-950 disabled:opacity-45">save</button>
    </div>
  );
}
function NameEdit({ current, busy, onSave }: { current: string; busy: boolean; onSave: (v: string) => void }) {
  const [v, setV] = useState(current);
  const ok = v.trim().length > 0 && v.trim() !== current && !busy;
  return (
    <div className="flex gap-1.5">
      <input
        value={v}
        onChange={(e) => setV(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && ok) onSave(v.trim()); }}
        maxLength={120}
        spellCheck={false}
        className="flex-1 rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1.5 text-[12px] outline-none focus:border-cyan-400/60"
      />
      <button disabled={!ok} onClick={() => onSave(v.trim())} className="rounded-lg bg-zinc-100 px-3 py-1.5 text-[12px] font-semibold text-zinc-950 disabled:opacity-45">save</button>
    </div>
  );
}
function RenameDialog({ name, kind, jobCount, busy, onCancel, onCommit }: {
  name: string; kind: string; jobCount: number; busy: boolean; onCancel: () => void; onCommit: (v: string) => void;
}) {
  const [v, setV] = useState(name);
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const t = setTimeout(() => { ref.current?.focus(); ref.current?.select(); }, 30); // mockup: pre-filled + focus/select on mount
    return () => clearTimeout(t);
  }, []);
  const ok = v.trim().length > 0 && v.trim() !== name && !busy;
  return (
    <div className="renameDlg fixed inset-0 z-[75] flex items-center justify-center bg-black/62" onClick={onCancel}>
      <div className="w-[min(480px,92vw)] rounded-xl border border-zinc-700 bg-zinc-950 p-5 shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <h3 className="mb-2 text-[14.5px] font-medium">rename “{name}”</h3>
        <p className="mb-3 text-[12px] leading-relaxed text-zinc-400">Renaming updates the label, its share wires and every reference in this workspace. The old name is kept in the audit trail (like goal history).</p>
        <div className="mb-3 space-y-1 text-[11px] text-zinc-400">
          <div><b className="font-semibold text-zinc-200">kind</b> — {kind === "mutual" ? "mutual-swarm ⇌ (bucket)" : "project"}</div>
          <div><b className="font-semibold text-zinc-200">jobs</b> — {jobCount} (stay filed) · <b className="font-semibold text-zinc-200">wires</b> — re-label in place</div>
          <div><b className="font-semibold text-zinc-200">audit</b> — old name kept, recorded with who/when</div>
        </div>
        <input
          ref={ref}
          value={v}
          onChange={(e) => setV(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && ok) onCommit(v.trim()); }}
          maxLength={120}
          spellCheck={false}
          className="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-2 text-[12.5px] outline-none focus:border-cyan-400/60"
        />
        <div className="mt-3 flex justify-end gap-2">
          <button className="rounded-lg border border-zinc-700 px-3 py-1.5 text-[12px] text-zinc-400 hover:text-zinc-200" onClick={onCancel}>cancel</button>
          <button data-go disabled={!ok} onClick={() => onCommit(v.trim())} className="rounded-lg bg-zinc-100 px-3 py-1.5 text-[12px] font-semibold text-zinc-950 hover:bg-white disabled:cursor-not-allowed disabled:opacity-45">rename</button>
        </div>
      </div>
    </div>
  );
}
function UndeliverModal({ name, onCancel, onSubmit }: { name: string; onCancel: () => void; onSubmit: (reason: string) => void }) {
  const [reason, setReason] = useState("");
  const ok = reason.trim().length >= 5;
  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/62" onClick={onCancel}>
      <div className="w-[min(480px,92vw)] rounded-xl border border-zinc-700 bg-zinc-950 p-5 shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <h3 className="mb-2 text-[14.5px] font-medium">mark “{name}” undelivered?</h3>
        <p className="mb-3 text-[12px] leading-relaxed text-zinc-400">This reopens the project on the <b className="text-zinc-200">Active swarms</b> board. A <b className="text-zinc-200">reason is required</b> and recorded with who/when. Delivery snapshots are reverted (copied jobs return to their buckets).</p>
        <div className="mb-3">
          <div className="mb-1 text-[9.5px] font-bold uppercase tracking-wide text-zinc-500">reason (required · min 5 chars)</div>
          <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} placeholder="e.g. goal changed — price source deprecated, reopening to re-scope" className="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-2 text-[12px] outline-none" />
        </div>
        <div className="flex justify-end gap-2">
          <button className="rounded-lg border border-zinc-700 px-3 py-1.5 text-[12px] text-zinc-400 hover:text-zinc-200" onClick={onCancel}>cancel</button>
          <button disabled={!ok} onClick={() => onSubmit(reason.trim())} className="rounded-lg border-amber-400 bg-amber-400 px-3 py-1.5 text-[12px] font-semibold text-amber-950 disabled:cursor-not-allowed disabled:opacity-45">yes — mark undelivered</button>
        </div>
      </div>
    </div>
  );
}
