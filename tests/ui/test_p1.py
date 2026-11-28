"""P1 — pure UI, low risk (docs/ui-qol-plan.md items 3 · 6 · 5 · 2 + mockup choreography).

  T1  hover glow (item 3) — colour-matched outer box-shadow ring, 0→1 fade ~180 ms
  T2  ＋ chevron TL↔TR (item 6) — 📌 menu gone; ◄/► edge chevron; bl/br migrate
  T3  legend collapse + slide (item 5) — ▾/ⓘ toggle; slides right, stops at zoomctl
  T4  moveable swarm-card (item 2) — ⠿ header drag; connectors re-route; reset on close
  T4b swarm-card hides while a job card is dragged, returns on cancel (mockup S.panelHidden)
  T5  close → FIT (mockup closeHub → fitToCircles, not a 100%/origin snap)

Run:  python tests/ui/test_p1.py     (red until the build lands, green after)
"""
import math
import sys

sys.path.insert(0, __file__.replace("\\", "/").rsplit("/", 1)[0] if False else ".")
from common import (  # noqa: E402
    T, canvas_box, circles_of, find_free_point, launch, mouse_drag, open_swarm, zoom_pct,
)

BASELINE_CONSOLE_ERRORS = ("Failed to load resource",)  # pre-existing 404 noise (favicon)


def new_errors(errs):
    return [e for e in errs if not any(b in e for b in BASELINE_CONSOLE_ERRORS)]


# ─────────────────────────────────────────────────────────────────────────────
def t1_hover_glow(page, t):
    print("T1 — hover glow (item 3)")
    proj = page.locator(".circle[data-cname='Dokkaebi DEV']")
    glow = proj.locator(".glow")
    if not t.ok(glow.count() >= 1, "glow element present on project circle"):
        return
    t.ok(float(glow.evaluate("el => getComputedStyle(el).opacity")) < 0.05, "glow hidden at rest")
    proj.hover()
    page.wait_for_timeout(320)
    op = float(glow.evaluate("el => getComputedStyle(el).opacity"))
    t.ok(op > 0.9, f"glow fades in on hover (opacity={op})")
    sh = glow.evaluate("el => getComputedStyle(el).boxShadow")
    t.ok("161, 161, 170" in sh, f"project glow = steel ring: {sh[:100]}")
    page.mouse.move(10, 10)
    page.wait_for_timeout(360)
    t.ok(float(glow.evaluate("el => getComputedStyle(el).opacity")) < 0.05, "glow fades out")
    # mutual → violet
    mut = page.locator(".circle[data-cname='MUTUAL-SWARM']")
    mg = mut.locator(".glow")
    if t.ok(mg.count() >= 1, "glow element present on mutual circle"):
        mut.hover()
        page.wait_for_timeout(320)
        msh = mg.evaluate("el => getComputedStyle(el).boxShadow")
        t.ok("196, 181, 253" in msh, f"mutual glow = violet ring: {msh[:100]}")
        page.mouse.move(10, 10)


# ─────────────────────────────────────────────────────────────────────────────
def t2_chevron(page, t):
    print("T2 — ＋ chevron TL↔TR (item 6)")
    t.ok(page.locator(".plusPin").count() == 0, "legacy 📌 corner menu removed")
    chev = page.locator(".plusChev")
    if not t.ok(chev.count() >= 1, "edge chevron present"):
        return

    def stored_corner():
        return page.evaluate(
            "() => (JSON.parse(localStorage.getItem('dokkaebi_swarm_v2') || '{}').plusCorner)"
        )

    def reload_swarm():
        page.reload(wait_until="networkidle", timeout=30000)
        try:
            page.wait_for_selector(".circle", timeout=15000)
        except Exception:
            pass
        page.wait_for_timeout(800)

    page.evaluate("localStorage.setItem('dokkaebi_swarm_v2', JSON.stringify({plusCorner:'tl'}))")
    reload_swarm()
    t.ok(stored_corner() == "tl", "starts TL (normalized)")
    t.ok("►" in chev.inner_text(), "TL state: chevron ► (points at the other corner)")
    x0 = chev.bounding_box()["x"]
    chev.click()
    page.wait_for_timeout(250)
    t.ok(stored_corner() == "tr", f"chevron toggles to TR (stored={stored_corner()})")
    t.ok("◄" in chev.inner_text(), "TR state: chevron ◄ (points left)")
    x1 = chev.bounding_box()["x"]
    t.ok(x1 > x0 + 100, f"button + chevron moved to the right edge (x {x0:.0f} → {x1:.0f})")
    chev.click()
    page.wait_for_timeout(250)
    t.ok(stored_corner() == "tl", f"chevron toggles back to TL (stored={stored_corner()})")

    # migration: saved bl/br → nearest top corner
    page.evaluate("localStorage.setItem('dokkaebi_swarm_v2', JSON.stringify({plusCorner:'bl'}))")
    reload_swarm()
    t.ok(stored_corner() == "tl", f"saved 'bl' migrates to 'tl' (stored={stored_corner()})")
    page.evaluate("localStorage.setItem('dokkaebi_swarm_v2', JSON.stringify({plusCorner:'br'}))")
    reload_swarm()
    t.ok(stored_corner() == "tr", f"saved 'br' migrates to 'tr' (stored={stored_corner()})")
    # restore a known corner for later tests
    page.evaluate("localStorage.setItem('dokkaebi_swarm_v2', JSON.stringify({plusCorner:'tl'}))")
    reload_swarm()


# ─────────────────────────────────────────────────────────────────────────────
def t3_legend(page, t):
    print("T3 — legend collapse + slide (item 5)")
    leg = page.locator("#legend")
    tog = page.locator(".lgToggle")
    if not t.ok(tog.count() >= 1, "collapse toggle present"):
        return
    # TODO item 4 (2026-11-28): legend now STARTS collapsed — ⓘ chip, body hidden.
    t.ok("ⓘ" in tog.inner_text(), "starts collapsed (ⓘ chip)")
    t.ok(not page.locator(".lgBody").is_visible(), "body hidden by default")
    # expand → ▾, body visible
    tog.click()
    page.wait_for_timeout(280)
    t.ok("▾" in tog.inner_text(), "expanded shows ▾")
    t.ok(page.locator(".lgBody").is_visible(), "body visible when expanded")
    # collapse → ⓘ, body hidden
    tog.click()
    page.wait_for_timeout(280)
    t.ok(not page.locator(".lgBody").is_visible(), "body hidden when collapsed")
    t.ok("ⓘ" in tog.inner_text(), "collapsed shows ⓘ chip")
    # re-expand for the slide assertions below (they measure the full legend rect)
    tog.click()
    page.wait_for_timeout(280)
    t.ok(page.locator(".lgBody").is_visible(), "body restored on expand")

    cb = canvas_box(page)
    base_x = cb["x"] + 12

    # The default fit layout may leave a circle over the legend band (e.g. "Total BS" at
    # rest) — establish a genuinely clear state first, then assert the base position.
    if t.ok(_clear_legend(page), "legend zone cleared (overlapping circle(s) moved to free points)"):
        legb0 = leg.bounding_box()
        t.ok(abs(legb0["x"] - base_x) < 2, f"legend at base left when clear (x={legb0['x']:.1f}, base={base_x})")

        # slide: place a circle in the bottom band, right side — far enough that the
        # required clearance exceeds the zoomctl stop, so the legend must clamp there
        band = band_free_point(page)
        if t.ok(band is not None, "a band drop point exists (bottom band, right side)"):
            # grab the drag source through its skin — a circle center is a job chip
            # (D1 drag source), so a center press would drag the job instead of the
            # circle. Source = 'Total BS' when present, else the largest project circle
            # on the current board: board membership is LIVE data ('Total BS' was
            # marked delivered 2026-11-26, which took it off the active board and broke
            # the hardcoded name — the slide mechanics under test don't depend on it).
            src = pick_drag_source(page)
            pp = circle_press_point(page, src) if src else None
            if t.ok(pp is not None, f"a skin press point exists on {src!r} (not on its chip)"):
                mouse_drag(page, pp["x"], pp["y"], band["x"], band["y"], steps=16)
                page.wait_for_timeout(550)
            legb = leg.bounding_box()
            zc = page.locator("#zoomctl").bounding_box()
            t.ok(legb["x"] > base_x + 2, f"legend slid right past the circle (x={legb['x']:.1f} > {base_x})")
            t.ok(legb["x"] + legb["width"] <= zc["x"] + 1,
                 f"legend stops at the zoom bar (legR={legb['x'] + legb['width']:.1f} ≤ zcL={zc['x']:.1f})")
            gap = zc["x"] - (legb["x"] + legb["width"])
            t.ok(abs(gap - 10) <= 2, f"stop gap is the mock's 10px (got {gap:.1f})")

            # clear → legend returns to base (90px zone clearance > the circle's screen radius)
            free = find_free_point(page, 90)
            if t.ok(free is not None, "a free drop point exists"):
                # Grab it through the SKIN again — the fixed "8px above the legend top"
                # point works for small circles, but job chips sit a fixed px height from
                # the face top, so on a large circle that grab lands ON a chip: pointerdown
                # on a chip starts a JOB drag (D1), the circle never moves, and the legend
                # stays clamped. circle_press_point rejects chip/button candidates and any
                # point covered by the legend overlay (z-20, elementFromPoint → the legend
                # element → el.contains fails → candidate dropped).
                pp2 = circle_press_point(page, src)
                if t.ok(pp2 is not None, f"the circle is still skin-pressable at the band ({src!r})"):
                    # Grab-and-carry: the circle moves by the pointer DELTA, so to park
                    # the circle CENTER on the free point the pointer must end at
                    # grab + (free − center). Dropping the pointer directly on the free
                    # point leaves the circle center offset by the grab offset — off the
                    # canvas edge that trips commitCircleMove's auto-frame ("circle
                    # landed outside the view" → refit), which re-frames the world and can
                    # drift a neighbour (e.g. swarm-v2) into the legend band.
                    c2 = page.locator(f".circle[data-cname='{src}']").bounding_box()
                    ccx = c2["x"] + c2["width"] / 2
                    ccy = c2["y"] + c2["height"] / 2
                    tx = pp2["x"] + (free["x"] - ccx)
                    ty = pp2["y"] + (free["y"] - ccy)
                    mouse_drag(page, pp2["x"], pp2["y"], tx, ty, steps=16)
                    page.wait_for_timeout(550)
                    legb2 = leg.bounding_box()
                    t.ok(abs(legb2["x"] - base_x) < 2, f"legend returns to base when clear (x={legb2['x']:.1f})")


# ─────────────────────────────────────────────────────────────────────────────
def _circles_overlapping(page, leg):
    """Names of circles whose screen bbox intersects the legend rect (6px slop)."""
    return page.evaluate(
        """(leg) => {
            const out = [];
            for (const el of document.querySelectorAll('.circle')) {
                const b = el.getBoundingClientRect();
                const hit = !(b.right < leg.x - 6 || b.left > leg.x + leg.w + 6 ||
                              b.bottom < leg.y - 6 || b.top > leg.y + leg.h + 6);
                if (hit) out.push(el.getAttribute('data-cname'));
            }
            return out;
        }""",
        leg,
    )


def circle_press_point(page, name):
    """A press point on the circle's OWN skin — not on a job chip / action button.

    D1 (2026-11-26): job chips are pointer-drag SOURCES (mockup parity), and the
    circle's drag guard bails on `closest("button,.jobCard")` — so pressing a chip
    drags the JOB, never the circle. elementFromPoint skips pointer-events:none
    layers (face/name/count) and reports the topmost real layer, so a skin hit is
    guaranteed to start the CIRCLE drag. (A point covered by the legend/zoomctl
    overlay is rejected the same way — `el.contains(at)` fails.)"""
    return page.evaluate(
        """(name) => {
            const el = document.querySelector(`.circle[data-cname='${name}']`);
            if (!el) return null;
            const b = el.getBoundingClientRect();
            const cx = b.x + b.width / 2, cy = b.y + b.height / 2, R = b.width / 2;
            const cands = [[cx, cy]];
            for (let a = 0; a < 12; a++) {
                const th = a * Math.PI / 6;
                for (const rr of [0.8, 0.55, 0.3])
                    cands.push([cx + Math.cos(th) * R * rr, cy + Math.sin(th) * R * rr]);
            }
            for (const [x, y] of cands) {
                const at = document.elementFromPoint(x, y);
                if (at && el.contains(at) && !at.closest("button") && !at.closest(".jobCard"))
                    return {x, y};
            }
            return null;
        }""",
        name,
    )


def pick_drag_source(page):
    """T3's drag source: a circle that actually exists on the CURRENT board.

    Prefers 'Total BS' (the original fixture) so behavior is unchanged while that
    project is on the active board; otherwise falls back to the remaining project
    circles largest-first (the mutual bucket is skipped). Returns the first name
    with a pressable skin point, or None if the board has no usable circle."""
    names = page.evaluate(
        """() => {
            const els = [...document.querySelectorAll('.circle')];
            const names = els
                .map((el) => el.getAttribute('data-cname'))
                .filter((n) => n && n !== 'MUTUAL-SWARM');
            const width = (n) => {
                const el = els.find((x) => x.getAttribute('data-cname') === n);
                return el ? el.getBoundingClientRect().width : 0;
            };
            names.sort((a, b) => {
                const pa = a === 'Total BS' ? 0 : 1, pb = b === 'Total BS' ? 0 : 1;
                if (pa !== pb) return pa - pb;
                return width(b) - width(a);
            });
            return names;
        }"""
    )
    for n in names:
        if circle_press_point(page, n):
            return n
    return None


def _clear_legend(page):
    """Drag every circle overlapping the legend band to a free point, until clear.
    (Grabs the circle through its skin — a chip press is a job-drag source, D1.)"""
    for _ in range(8):
        leg = page.locator("#legend").bounding_box()
        names = _circles_overlapping(page, leg)
        if not names:
            return True
        pp = circle_press_point(page, names[0])
        free = find_free_point(page, 90)
        if pp is None or free is None:
            return False
        mouse_drag(page, pp["x"], pp["y"], free["x"], free["y"], steps=16)
        page.wait_for_timeout(500)
    leg = page.locator("#legend").bounding_box()
    return not _circles_overlapping(page, leg)


def band_free_point(page):
    """A point in the legend's bottom band, clear of every circle and of zoomctl.

    D1-era board-state fix (2026-11-26): the scan window is capped at the legend's
    right edge. The legend only slides when a dropped circle OVERLAPS its band, so a
    rightmost-first scan that lands OUTSIDE the legend's x-range (a board layout where
    the right band is free) drops a circle that triggers no slide — the old scan did
    exactly that. The lower bound stays ≥ 480 so the required clearance (circle r + 10)
    still exceeds the zoomctl stop and the clamp is exercised."""
    return page.evaluate(
        """() => {
            const leg = document.querySelector('#legend');
            const zc = document.querySelector('#zoomctl');
            if (!leg || !zc) return null;
            const lg = leg.getBoundingClientRect();
            const zcR = zc.getBoundingClientRect();
            const zy = lg.y + lg.height / 2;
            const circles = [...document.querySelectorAll('.circle')].map((el) => {
                const b = el.getBoundingClientRect();
                return {cx: b.x + b.width / 2, cy: b.y + b.height / 2, r: Math.max(b.width, b.height) / 2};
            });
            const clear = (gx, gy) => circles.every((o) => Math.hypot(gx - o.cx, gy - o.cy) > o.r + 95);
            const hi = Math.min(zcR.x - 80, lg.x + lg.width - 80);
            for (let gx = hi; gx > 480; gx -= 14)
                if (clear(gx, zy)) return {x: gx, y: zy};
            return null;
        }"""
    )


def t4_movable_panel(page, t):
    print("T4 — moveable swarm-card (item 2)")
    page.locator(".circle[data-cname='Dokkaebi DEV']").click()
    page.wait_for_timeout(500)
    panel = page.locator(".panel")
    if not t.ok(panel.is_visible(), "panel opens on click"):
        return
    grip = page.locator(".grip")
    if not t.ok(grip.count() >= 1, "⠿ drag grip present on the header"):
        return
    hint = page.evaluate("() => { const h = document.querySelector('[class*=\"border-amber-500/35\"]'); return h ? h.textContent : ''; }")
    t.ok("drag ⠿ header" in hint, "hint bar names the move cue")

    b0 = panel.bounding_box()
    # The panel's WORLD position (cardLayout values) — the invariant for the re-open
    # check below. (The screen bbox is NOT stable across opens: the close→FIT view
    # after T3's circle moves need not equal the first open's view, so the same world
    # panel can sit at different screen coords — that's the view, not the panel.)
    s0 = page.evaluate(
        "() => { const p = document.querySelector('.panel'); "
        "return {l: parseFloat(p.style.left), t: parseFloat(p.style.top)}; }")
    g = grip.bounding_box()
    # The panel lives in world space and is clamped to the world bounds (mock panelLayout,
    # lines 770-771, verbatim in the live cardL). Mirror that math for the expectation:
    # pointer delta → world delta (÷zoom) → clamp → back to screen (×zoom).
    pred = page.evaluate(
        """(d) => {
            const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
            const p = document.querySelector('.panel');
            const world = document.querySelector('.circle').parentElement;
            const z = parseFloat(world.style.transform.match(/scale\\(([-\\d.]+)\\)/)[1]);
            const ox = parseFloat(p.style.left), oy = parseFloat(p.style.top);
            // panelW/panelH are the cardLayout LAYOUT values (the live clamp uses those —
            // onPanelHeadPointerDown clamps with cardL.panel.panelH, not the rendered
            // height): lib/swarm.ts cardLayout — colW=268 rowH=170 gap=12 cols=2,
            // panelW = 2*268 + 12 + 26; panelH = rows*170 + (rows-1)*12 + 96, rows = ceil(n/2)
            const pw = parseFloat(p.style.width);
            const n = document.querySelectorAll('.panel .jobCard').length;
            const rows = Math.max(1, Math.ceil(n / 2));
            const ph = rows * 170 + (rows - 1) * 12 + 96;
            return {
                dx: (clamp(ox + d.dx / z, 10, 1980 - pw - 10) - ox) * z,
                dy: (clamp(oy + d.dy / z, 10, 1150 - ph - 10) - oy) * z,
            };
        }""",
        {"dx": 150, "dy": 100},
    )
    mouse_drag(page, g["x"] + g["width"] / 2, g["y"] + g["height"] / 2, g["x"] + g["width"] / 2 + 150, g["y"] + g["height"] / 2 + 100, steps=14)
    page.wait_for_timeout(300)
    b1 = panel.bounding_box()
    dx, dy = b1["x"] - b0["x"], b1["y"] - b0["y"]
    t.ok(math.hypot(dx - pred["dx"], dy - pred["dy"]) < 4,
         f"panel follows the pointer 1:1 within the world clamp (Δ=({dx:.1f},{dy:.1f}), predicted ({pred['dx']:.1f},{pred['dy']:.1f}))")
    # "moved" = beyond noise in at least one axis. The panel's default world
    # position is board-dependent and can sit near the world's bottom edge, so the
    # +100px vertical leg of this drag may clamp to a small dy — the 1:1 check above
    # already verifies the exact (clamped) delta; don't require headroom in BOTH axes.
    t.ok(dx > 100 or dy > 40, f"panel actually moved (Δ=({dx:.1f},{dy:.1f}))")
    t.ok(panel.is_visible(), "panel stays where dropped")

    # close → reopen: the default cardLayout position returns (panelPos reset) —
    # asserted in WORLD space (style left/top), per the invariant above
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    t.ok(not panel.is_visible(), "Esc closes the panel")
    page.locator(".circle[data-cname='Dokkaebi DEV']").click()
    page.wait_for_timeout(500)
    s2 = page.evaluate(
        "() => { const p = document.querySelector('.panel'); "
        "return {l: parseFloat(p.style.left), t: parseFloat(p.style.top)}; }")
    # The side (left/right of the hub) is re-chosen from the hub's SCREEN position at
    # open time (lib/swarm.ts frameOpen: on-screen x < 50% → right, else left). After
    # close→FIT the hub sits on the other screen half in some view sequences, so the
    # re-open side may FLIP — the panel then defaults to the OTHER side's px, exactly
    # 2*hub.r + 2*PANEL_OFFSET + panelW away (cardLayout px formula, PANEL_OFFSET=48).
    # Both defaults are valid "panelPos reset" states; py is side-independent.
    side = page.evaluate(
        """() => {
            const p = document.querySelector('.panel');
            const hub = document.querySelector(".circle[data-cname='Dokkaebi DEV']");
            const world = hub.parentElement;
            const z = parseFloat(world.style.transform.match(/scale\\(([-\\d.]+)\\)/)[1]);
            const hr = (hub.getBoundingClientRect().width / 2) / z;
            const pw = parseFloat(p.style.width);
            return 2 * hr + 2 * 48 + pw;   // px(right) − px(left), PANEL_OFFSET=48
        }""")
    dl = s2["l"] - s0["l"]
    t.ok((abs(dl) < 4 or abs(abs(dl) - side) < 4) and abs(s2["t"] - s0["t"]) < 4,
         f"re-open returns a default world position (panelPos reset; Δ=({dl:.1f},{s2['t'] - s0['t']:.1f}) world px, inter-side Δ={side:.1f})")


def t4b_panel_hidden_during_job_drag(page, t):
    print("T4b — swarm-card hides while a job card is dragged")
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    page.locator(".circle[data-cname='Dokkaebi DEV']").click()
    page.wait_for_timeout(500)
    panel = page.locator(".panel")
    t.ok(panel.is_visible(), "panel open (precondition)")
    t.ok(panel.locator(".jobCard").count() >= 1, "a job card is present in the panel")
    # Job cards use the mockup's pointer-drag model (D1, 2026-11-26): pointerdown on
    # the card begins the drag (panel hides); release = pointerup. Release at a
    # guaranteed-free canvas point → cancel path, no re-file, data untouched.
    free = find_free_point(page, margin=80)
    log = page.evaluate(
        """async (free) => {
            const wait = (ms) => new Promise((r) => setTimeout(r, ms));
            const card = document.querySelector('.panel .jobCard');
            if (!card) return ['no card'];
            const b = card.getBoundingClientRect();
            const fire = (type, el2, cx, cy) => el2.dispatchEvent(new PointerEvent(type, {
                bubbles: true, cancelable: true, clientX: cx, clientY: cy,
                button: 0, buttons: 1, pointerId: 1, isPrimary: true,
            }));
            const state = () => { const p = document.querySelector('.panel');
              return p ? (p.offsetParent === null ? 'hidden' : 'shown') : 'absent'; };
            const out = ['before=' + state()];
            fire('pointerdown', card, b.x + b.width / 2, b.y + b.height / 2);
            await wait(150);
            out.push('mid=' + state());
            fire('pointermove', window, free.x, free.y);
            await wait(150);
            fire('pointerup', window, free.x, free.y);   // cancel path: released over empty canvas
            await wait(250);
            out.push('after=' + state());
            return out;
        }""",
        free,
    )
    t.ok("mid=hidden" in (log or [""]), f"panel hidden while the job card is dragged (log={log})")
    t.ok("after=shown" in (log or [""]) and panel.is_visible(),
         f"panel returns after the drag ends (no drop → cancel path) (log={log})")


# ─────────────────────────────────────────────────────────────────────────────
def t5_close_returns_to_fit(page, t):
    print("T5 — close returns the view to FIT (not a 100%/origin snap)")
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    # drive the view to a known non-fit state: 100% / origin via the 1:1 button
    page.locator("#zoomctl button[title='100% / origin']").click()
    page.wait_for_timeout(250)
    pre = zoom_pct(page)
    t.ok(abs(pre - 100) < 0.5, f"precondition: view at 100% (got {pre}%)")
    # open a circle (fitOpen changes the zoom)
    page.locator(".circle[data-cname='Dokkaebi DEV']").click()
    page.wait_for_timeout(400)
    open_zoom = zoom_pct(page)
    page.keyboard.press("Escape")
    page.wait_for_timeout(350)
    post = zoom_pct(page)
    # expected fit: fitToCircles(boardCircles, canvas, margin=80) → z = clamp(min((cw-80)/w,(ch-80)/h), .25, 2)
    expected = page.evaluate(
        """() => {
            const leg = document.querySelector('#legend');
            const c = leg && leg.parentElement;
            const cb = c.getBoundingClientRect();
            let minX = 1e9, minY = 1e9, maxX = -1e9, maxY = -1e9;
            for (const el of document.querySelectorAll('.circle')) {
                const b = el.getBoundingClientRect();
                const t = el.parentElement; // the transformed world layer
                const m = t.style.transform.match(/translate\\(([-\\d.]+)px,\\s*([\\d.-]+)px\\)\\s*scale\\(([-\\d.]+)\\)/);
                const z = parseFloat(m[3]), px = parseFloat(m[1]), py = parseFloat(m[2]);
                const wx = (b.x - px) / z, wy = (b.y - py) / z;
                const ww = b.width / z, wh = b.height / z;
                minX = Math.min(minX, wx); maxX = Math.max(maxX, wx + ww);
                minY = Math.min(minY, wy); maxY = Math.max(maxY, wy + wh);
            }
            const z = Math.min(Math.max(Math.min((cb.width - 80) / (maxX - minX), (cb.height - 80) / (maxY - minY)), 0.25), 2);
            return Math.round(z * 100);
        }"""
    )
    t.ok(abs(post - expected) <= 1,
         f"close → FIT zoom ({post}% vs expected {expected}%; open was {open_zoom}%, pre was {pre}%)")


# ─────────────────────────────────────────────────────────────────────────────
def main():
    t = T("P1 UI QoL")
    pw, browser, page, errs = launch()
    try:
        open_swarm(page, wait_ms=3000)
        t1_hover_glow(page, t)
        t2_chevron(page, t)
        t3_legend(page, t)
        t4_movable_panel(page, t)
        t4b_panel_hidden_during_job_drag(page, t)
        t5_close_returns_to_fit(page, t)
        ne = new_errors(errs)
        t.ok(not ne, f"no new console errors ({len(errs)} total)", str(ne[:3]))
    finally:
        browser.close()
        pw.stop()
    sys.exit(t.finish())


if __name__ == "__main__":
    main()
