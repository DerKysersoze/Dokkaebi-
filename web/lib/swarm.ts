// Swarm view v2 — persisted state + deterministic layout/view math
// (docs/swarm-v2.md; the approved behavioral spec is docs/mockups/swarm-v2/index.html).
//
// This module is framework-agnostic (pure math + localStorage). It is a
// per-browser convenience layer and is NEVER the source of truth: if the save
// is missing, corrupt, or a fresh user opens the app, a deterministic default
// layout is recomputed from the live circle list. Circle radius always derives
// from the current job count, so the surface self-heals as data grows.
//
// v2 model: an unbounded "world" (logical pixels) that the viewport maps to
// screen via `translate(pan) scale(zoom)` — zoom 0.25..3 at the cursor, free
// pan, a collision separation pass, and phyllotaxis auto-arrange (R4).

export type SwarmView = "grid" | "board"; // grid = the approved nav-unification bucket/minicard surface (default) · the legacy swarm/graph surfaces are retired (phase 7, 2026-12-04) — a saved "swarm"/"graph" pref migrates to "grid" (loadSwarm)
export type SwarmBoard = "active" | "delivered" | "archived";
export type PlusCorner = "tl" | "tr" | "bl" | "br";

export type SwarmStored = {
  view?: SwarmView;
  /** which board is showing (active/delivered/archived) — v2 three-state switcher */
  board?: SwarmBoard;
  /** circle name -> center, in world pixels (free placement, resolved by the separation pass) */
  pos?: Record<string, { x: number; y: number }>;
  zoom?: number;
  pan?: { x: number; y: number };
  /** unsorted tray open (default true) — collapses to a thin rail to free canvas space */
  trayOpen?: boolean;
  /** the ＋ new-project button's pinned screen corner (default top-left) */
  plusCorner?: PlusCorner;
  /** item 4b — panel option: "A" pager-only | "B" pager + folder view (default B) */
  panelMode?: "A" | "B";
};

const KEY = "dokkaebi_swarm_v2";

const CORNERS: PlusCorner[] = ["tl", "tr", "bl", "br"];

function finite(n: unknown): n is number {
  return typeof n === "number" && Number.isFinite(n);
}

export function loadSwarm(): SwarmStored {
  if (typeof window === "undefined") return { view: "grid" };
  try {
    const raw = window.localStorage.getItem(KEY);
    if (!raw) return { view: "grid" };
    const s = JSON.parse(raw);
    if (typeof s !== "object" || s === null) return {};
    const out: SwarmStored = {};
    if (s.view === "grid" || s.view === "board") out.view = s.view; // saved "swarm"/"graph" (retired) fall through → default "grid" below
    if (s.board === "active" || s.board === "delivered" || s.board === "archived") out.board = s.board;
    if (typeof s.trayOpen === "boolean") out.trayOpen = s.trayOpen;
    // item 6 (2026-11-25): only TL/TR exist now — a saved bl/br migrates to the nearest top corner
    const pc = s.plusCorner as PlusCorner;
    if (CORNERS.includes(pc)) out.plusCorner = pc === "bl" ? "tl" : pc === "br" ? "tr" : pc;
    if (s.panelMode === "A" || s.panelMode === "B") out.panelMode = s.panelMode;
    if (finite(s.zoom) && s.zoom >= 0.25 && s.zoom <= 3) out.zoom = s.zoom;
    if (s.pan && finite((s.pan as any).x) && finite((s.pan as any).y)) {
      out.pan = { x: (s.pan as any).x, y: (s.pan as any).y };
    }
    if (s.pos && typeof s.pos === "object") {
      const pos: Record<string, { x: number; y: number }> = {};
      let ok = true;
      for (const [k, v] of Object.entries(s.pos as Record<string, unknown>)) {
        const p = v as { x?: unknown; y?: unknown } | null;
        if (p && typeof p === "object" && finite(p.x) && finite(p.y) && Math.abs(p.x) < 20000 && Math.abs(p.y) < 20000) {
          pos[k] = { x: p.x as number, y: p.y as number };
        } else ok = false;
      }
      if (ok) out.pos = pos; // any corrupt entry -> drop the whole save, defaults stand in
    }
    if (!out.view) out.view = "grid"; // grid is the default surface (deployment decision 1, 2026-11-30)
    return out;
  } catch {
    return { view: "grid" }; // unreadable -> deterministic defaults
  }
}

export function saveSwarm(patch: Partial<SwarmStored>) {
  if (typeof window === "undefined") return;
  try {
    const cur = loadSwarm();
    const next: SwarmStored = { ...cur, ...patch };
    window.localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    /* storage is a nicety — never block the UI on it */
  }
}

/** Back to the deterministic default layout (keeps view/board prefs). */
export function resetSwarmLayout() {
  saveSwarm({ pos: {}, zoom: undefined, pan: undefined });
}

// ---- world + shapes --------------------------------------------------------
/** Logical world size (the clamp boundary for free placement). */
export const WORLD = { w: 1980, h: 1150 };

/** Circle radius grows with the jobs it contains — compact when small, roomy when full. */
export const circleRadius = (nJobs: number) => Math.min(236, Math.max(132, 118 + nJobs * 14));

/** Mutual-swarm bucket box (R3, locked): a rounded-rect, distinct from the project circle. */
export const mutualSize = (nJobs: number) => {
  const r = circleRadius(nJobs);
  return { w: r * 2, h: r * 1.5 };
};

export type PlacedCircle = { name: string; x: number; y: number; r: number };

/**
 * Deterministic default layout — a phyllotaxis (sunflower) spiral from the
 * world center. Stable across reloads/browsers/users and non-overlapping by
 * construction (then settled by the separation pass). Index order = sorted
 * circle names, so the default is reproducible.
 */
export const defaultPos = (i: number): { x: number; y: number } => {
  const GA = 2.39996;
  const r = 60 + Math.sqrt(i) * 165;
  return {
    x: WORLD.w / 2 + r * Math.cos(i * GA),
    y: WORLD.h / 2 + r * Math.sin(i * GA),
  };
};

export const clamp = (v: number, a: number, b: number) => Math.min(Math.max(v, a), b);

export type Rect = { x: number; y: number; w: number; h: number };

/**
 * The ＋ button's no-go zone in CANVAS space (item 4a, mock plusRectScreen):
 * 74×74 button at an 18px inset, padded by 8px → a 90×90 exclusion rect. The
 * `topInset` parameter covers the live hint-bar shift (the button sits at top:64
 * while the hint bar is up).
 */
export function plusZoneScreen(canvas: { w: number; h: number }, corner: PlusCorner, topInset = 18): Rect {
  const m = 18, s = 74, pad = 8;
  const w = s + pad * 2, h = s + pad * 2;
  if (corner === "tl") return { x: m - pad, y: topInset - pad, w, h };
  if (corner === "tr") return { x: canvas.w - m - s + pad, y: topInset - pad, w, h };
  if (corner === "bl") return { x: m - pad, y: canvas.h - m - s + pad, w, h };
  return { x: canvas.w - m - s + pad, y: canvas.h - m - s + pad, w, h };
}

/** Screen (canvas) rect → world rect. The view maps world→screen as `screen = pan + world·zoom`. */
export function screenToWorldRect(r: Rect, view: Viewport): Rect {
  return {
    x: (r.x - view.pan.x) / view.zoom,
    y: (r.y - view.pan.y) / view.zoom,
    w: r.w / view.zoom,
    h: r.h / view.zoom,
  };
}

/**
 * Push circles out of a world rect (item 4a, mock pushOutOfPlus verbatim):
 * closest-point-on-rect test, center placed exactly r+10 from that point.
 * A center strictly inside the rect gets the mock's (1, 0.6) nudge. MUTATES x/y;
 * returns true if anything moved.
 */
export function pushOutOfPlus(cs: PlacedCircle[], zone: Rect): boolean {
  let pushed = false;
  for (const c of cs) {
    const cx = clamp(c.x, zone.x, zone.x + zone.w);
    const cy = clamp(c.y, zone.y, zone.y + zone.h);
    let dx = c.x - cx, dy = c.y - cy, d = Math.hypot(dx, dy);
    const lim = c.r + 10;
    if (d < lim) {
      if (d < 0.01) { dx = 1; dy = 0.6; d = Math.hypot(dx, dy); } // center inside → nudge out
      const ux = dx / d, uy = dy / d;
      c.x = cx + ux * lim;
      c.y = cy + uy * lim;
      pushed = true;
    }
  }
  return pushed;
}

/**
 * Separation pass (R4b/Q8): iterative pairwise push-apart so circles slide
 * gracefully out of the way and settle non-overlapping. Deterministic order by
 * name; 26px padding; <=48 iterations. Unbounded — circles may settle anywhere
 * (Figma/Miro model); the content-bounds view clamp keeps them in view instead.
 * MUTATES x/y.
 */
export function resolveCollisions(cs: PlacedCircle[]) {
  const list = cs.slice().sort((a, b) => a.name.localeCompare(b.name));
  for (let iter = 0; iter < 48; iter++) {
    let moved = false;
    for (let i = 0; i < list.length; i++)
      for (let k = i + 1; k < list.length; k++) {
        const a = list[i], b = list[k];
        let dx = b.x - a.x, dy = b.y - a.y;
        let d = Math.hypot(dx, dy) || 0.01;
        const min = a.r + b.r + 26;
        if (d < min) {
          const push = (min - d) / 2, ux = dx / d, uy = dy / d;
          a.x -= ux * push; a.y -= uy * push;
          b.x += ux * push; b.y += uy * push;
          moved = true;
        }
      }
    if (!moved) break;
  }
}

/** Auto-arrange (R4b): re-seed every circle onto the phyllotaxis spiral, then settle. */
export function autoArrange(cs: PlacedCircle[]) {
  const list = cs.slice().sort((a, b) => a.name.localeCompare(b.name));
  list.forEach((c, i) => {
    const p = defaultPos(i);
    c.x = p.x; c.y = p.y;
  });
  resolveCollisions(cs);
}

// ---- viewport math ---------------------------------------------------------
export type Viewport = { zoom: number; pan: { x: number; y: number } };
export const ZOOM_MIN = 0.25;
export const ZOOM_MAX = 3;

/** Zoom about a screen-space anchor point (cursor), keeping that world point fixed. */
export function zoomAt(view: Viewport, newZoom: number, cx: number, cy: number): Viewport {
  const nz = clamp(newZoom, ZOOM_MIN, ZOOM_MAX);
  const k = nz / view.zoom;
  return {
    zoom: nz,
    pan: { x: cx - (cx - view.pan.x) * k, y: cy - (cy - view.pan.y) * k },
  };
}

export type ContentBounds = { minX: number; minY: number; maxX: number; maxY: number };

/**
 * Content-bounds pan clamp (Figma/Miro-style): the board's content can neither be
 * pushed out of view nor scrolled past into dead space.
 *  · content SMALLER than the canvas  → must sit fully inside (may slide within the margins)
 *  · content LARGER than the canvas   → must cover the canvas (pan stays within the content)
 * Either way, zoom/pan can never push the bubbles out of the board's bounds.
 */
export function clampPanToContent(view: Viewport, b: ContentBounds, canvas: { w: number; h: number }): Viewport {
  const z = view.zoom;
  const L = -b.minX * z; // pan.x that puts the content's left edge at the canvas's left
  const R = canvas.w - b.maxX * z; // pan.x that puts the content's right edge at the canvas's right
  const T = -b.minY * z;
  const B = canvas.h - b.maxY * z;
  return {
    zoom: view.zoom,
    pan: {
      x: clamp(view.pan.x, Math.min(L, R), Math.max(L, R)),
      y: clamp(view.pan.y, Math.min(T, B), Math.max(T, B)),
    },
  };
}

/** Fit a set of circles in a canvas (css px) with margin; clamps zoom 0.25..2. */
export function fitToCircles(cs: PlacedCircle[], canvas: { w: number; h: number }, margin = 80): Viewport | null {
  if (!cs.length) return null;
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const c of cs) {
    minX = Math.min(minX, c.x - c.r); minY = Math.min(minY, c.y - c.r);
    maxX = Math.max(maxX, c.x + c.r); maxY = Math.max(maxY, c.y + c.r);
  }
  const z = clamp(Math.min((canvas.w - margin) / (maxX - minX), (canvas.h - margin) / (maxY - minY)), ZOOM_MIN, 2);
  return {
    zoom: z,
    pan: { x: canvas.w / 2 - ((minX + maxX) / 2) * z, y: canvas.h / 2 - ((minY + maxY) / 2) * z },
  };
}

/**
 * Item 4 (locked 2026-11-25): page 1 = EXACTLY 8 cards (2×4) so the panel is
 * always a known-bounded box that `fitOpen` can frame; extras go to page 2+.
 * Constants: PAGE=8 · COLS=2 · COLW=268 · ROWH=170 · GAP=12 · PANEL_HDR=96.
 * ROWH mirrors the live card pin in the SwarmView fan view (h-[170px] overflow-hidden);
 * the mock's 158px card had one fewer meta line, so the live pin is 12px taller.
 * KEEP THIS EQUAL TO THE RENDERED CARD HEIGHT — fitOpen frames the box it assumes.
 */
export const PAGE = 8;

export type CardPanel = { px: number; py: number; panelW: number; panelH: number };

/** Hub-edge → panel-edge gap (2026-11-27): the card sits NEXT TO the bubble, not 130px away. */
export const PANEL_OFFSET = 48;

/** On open: fit the hub + its card panel so the review cards land centered on screen.
 * Kept as the visibility-guaranteed fallback of `frameOpen` (and for any legacy caller). */
export function fitOpen(hub: PlacedCircle, panel: CardPanel, canvas: { w: number; h: number }): Viewport | null {
  if (!hub) return null;
  const pad = 40;
  const minX = Math.min(hub.x - hub.r, panel.px) - pad;
  const minY = Math.min(hub.y - hub.r, panel.py) - pad;
  const maxX = Math.max(hub.x + hub.r, panel.px + panel.panelW) + pad;
  const maxY = Math.max(hub.y + hub.r, panel.py + panel.panelH) + pad;
  const z = clamp(Math.min((canvas.w - 80) / (maxX - minX), (canvas.h - 80) / (maxY - minY)), ZOOM_MIN, 1.5);
  return {
    zoom: z,
    pan: { x: canvas.w / 2 - ((minX + maxX) / 2) * z, y: canvas.h / 2 - ((minY + maxY) / 2) * z },
  };
}

/**
 * Review-card grid for the expanded hub (R1). Two columns of 268x170 cards to
 * one side of the hub, vertically centered on it; PAGE cards per page (item 4).
 * `side` picks the panel side: "right" | "left", or "auto" = the legacy
 * world-half heuristic (kept for callers/tests that don't pass a side).
 * Gap hub↔panel = PANEL_OFFSET (tight adjacency, 2026-11-27).
 * Returns the panel box + each card's CENTER in world space for the requested page.
 */
export function cardLayout(
  hub: PlacedCircle,
  nJobs: number,
  world: { w: number; h: number } = WORLD,
  page = 0,
  side: "auto" | "left" | "right" = "auto",
): { panel: CardPanel; cards: { x: number; y: number }[] } {
  const colW = 268, rowH = 170, gap = 12, cols = 2;
  const n = Math.max(nJobs, 1);
  const start = page * PAGE;
  const count = Math.min(PAGE, Math.max(0, n - start));
  const rows = Math.max(1, Math.ceil(count / cols));
  const panelW = cols * colW + (cols - 1) * gap + 26;
  const panelH = rows * rowH + (rows - 1) * gap + 96;
  const toRight = side === "auto" ? hub.x < world.w / 2 : side === "right";
  const px = toRight ? hub.x + hub.r + PANEL_OFFSET : hub.x - hub.r - PANEL_OFFSET - panelW;
  const py = clamp(hub.y - panelH / 2, 40, world.h - panelH - 40);
  const cards = Array.from({ length: count }, (_, i) => ({
    x: px + 13 + (i % cols) * (colW + gap) + colW / 2,
    y: py + 78 + Math.floor(i / cols) * (rowH + gap) + rowH / 2,
  }));
  return { panel: { px, py, panelW, panelH }, cards };
}

export type OpenFrame = {
  side: "left" | "right";
  layout: { panel: CardPanel; cards: { x: number; y: number }[] };
  view: Viewport;
};

/**
 * Open framing (2026-11-27 — approved change to the mock spec's fitOpen contract):
 * the swarm-card opens NEXT TO the clicked circle. The old behavior centered the
 * hub+panel union on screen (bubble jumped to one side, panel 130px away on the
 * other, side chosen from the world half) — the card read as "opening elsewhere".
 *  · side = the bubble's FREE SCREEN side (on-screen x < 50% → panel right, else left)
 *  · zoom = fit hub + panel (ZOOM_MIN..1.5)
 *  · pan anchors the bubble near where it was clicked (it stays put; the card pops out beside it)
 *  · if hub + panel can't fit on the preferred side → retry the other side
 *  · last resort (neither fits, e.g. a very tall panel near a screen edge):
 *    union-centering via fitOpen — everything stays visible, same as before
 */
export function frameOpen(
  hub: PlacedCircle,
  nJobs: number,
  canvas: { w: number; h: number },
  view: Viewport,
  world: { w: number; h: number } = WORLD,
  page = 0,
): OpenFrame {
  // where the bubble is RIGHT NOW on screen (before the reframe)
  const sx = view.pan.x + hub.x * view.zoom;
  const sy = view.pan.y + hub.y * view.zoom;
  const preferred: "left" | "right" = sx < canvas.w / 2 ? "right" : "left";
  const other: "left" | "right" = preferred === "right" ? "left" : "right";

  const frameFor = (side: "left" | "right") => {
    const layout = cardLayout(hub, nJobs, world, page, side);
    const p = layout.panel;
    const minX = Math.min(hub.x - hub.r, p.px), maxX = Math.max(hub.x + hub.r, p.px + p.panelW);
    const minY = Math.min(hub.y - hub.r, p.py), maxY = Math.max(hub.y + hub.r, p.py + p.panelH);
    const z = clamp(Math.min((canvas.w - 80) / (maxX - minX), (canvas.h - 80) / (maxY - minY)), ZOOM_MIN, 1.5);
    const v: Viewport = { zoom: z, pan: { x: sx - hub.x * z, y: sy - hub.y * z } };
    const fits =
      v.pan.x + minX * z >= -1 && v.pan.x + maxX * z <= canvas.w + 1 &&
      v.pan.y + minY * z >= -1 && v.pan.y + maxY * z <= canvas.h + 1;
    return { side, layout, view: v, fits };
  };

  const a = frameFor(preferred);
  if (a.fits) return { side: a.side, layout: a.layout, view: a.view };
  const b = frameFor(other);
  if (b.fits) return { side: b.side, layout: b.layout, view: b.view };
  // last resort — the legacy union-centering guarantees visibility
  const view2 = fitOpen(hub, a.layout.panel, canvas);
  return { side: a.side, layout: a.layout, view: view2 || a.view };
}

// ---- board routing (three-state) ------------------------------------------
export type BoardState = { archived?: boolean; delivered?: boolean };

/** Active -> delivered -> archived precedence (a circle is in exactly one board). */
export function boardOf(p: BoardState): SwarmBoard {
  if (p.archived) return "archived";
  if (p.delivered) return "delivered";
  return "active";
}
