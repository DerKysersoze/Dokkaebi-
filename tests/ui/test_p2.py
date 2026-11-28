"""P2 — layout rules (docs/ui-qol-plan.md items 4 · 4a · 4b).

  T1  pagination (item 4)  — page 1 = exactly 8 cards (2×4); extras go to page 2+;
      pager ‹ 1/2 › in the panel header; ▦ folder view lists ALL 9 jobs;
      A/B option toggle (4b): A hides ▦ + closes an open folder view, B restores;
      panelMode persists in localStorage (default B).
  T2  ＋ no-go zone (item 4a) — nothing may sit under the ＋: a circle dropped with
      its center inside the zone is pushed out on settle — its final center is
      EXACTLY where the mock's settle math puts it (the test mirrors the app's own
      pipeline verbatim: committed pos → resolveCollisions → pushOutOfPlus; the
      push anchors F = P + (r+10)·u at P, the zone's closest point to the PRE-push
      center) — and the push must RENDER (the circle visibly relocates). The dashed
      "＋ zone" cue is visible while a circle is dragged, hidden at rest.

Fixtures: a dedicated "P2 Page Test" circle with exactly 9 jobs (API), so the test
never mutates the user's real circles.

Run:  python tests/ui/test_p2.py     (red until the build lands, green after)
"""
import json
import math
import sys
import urllib.request

from common import T, canvas_box, circles_of, find_free_point, launch, mouse_drag, open_swarm  # noqa: E402

CIRCLE = "P2 Page Test"
NJOBS = 9
PAGE = 8


def api(token, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        "http://localhost:8100" + path,
        data=data,
        headers={"content-type": "application/json", "authorization": f"Bearer {token}"},
        method=method,
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def make_fixtures(token) -> None:
    """Ensure the dedicated circle exists with EXACTLY NJOBS jobs (idempotent)
    and sits on the ACTIVE board (unarchive if a previous cleanup archived it)."""
    try:
        proj = api(token, "GET", "/api/v1/projects/" + urllib.request.quote(CIRCLE))
        have = len(proj.get("jobs", []))
        if proj.get("archived"):
            api(token, "POST", "/api/v1/projects/" + urllib.request.quote(CIRCLE) + "/unarchive")
    except urllib.error.HTTPError:
        api(token, "POST", "/api/v1/projects",
            {"name": CIRCLE, "kind": "project", "goal": "P2 pagination + 4a no-go zone test target"})
        have = 0
    agent = api(token, "POST", "/api/v1/agents", {"name": "p2-page-test", "provider": "custom"})
    aid = agent["id"]
    for i in range(have, NJOBS):
        api(token, "POST", "/api/v1/jobs",
            {"agent_id": aid, "task": f"P2 page job {i + 1}", "work_type": "planning", "project": CIRCLE})


def zone_rect(page):
    """The ＋ no-go zone in CANVAS space: the button's screen rect padded by 8px
    (mock plusRectScreen: m=18, s=74, pad=8 → zone = button ∘ 8px)."""
    b = page.locator(".plus").bounding_box()
    cb = canvas_box(page)
    if not b or not cb:
        return None
    return {
        "x": b["x"] - 8 - cb["x"], "y": b["y"] - 8 - cb["y"],
        "w": b["width"] + 16, "h": b["height"] + 16,
    }


def circle_in_zone(page, z):
    """Screen-space center of the first circle whose center sits inside the zone rect."""
    return page.evaluate(
        """(z) => {
            for (const el of document.querySelectorAll('.circle')) {
                const b = el.getBoundingClientRect();
                const cx = b.x + b.width / 2, cy = b.y + b.height / 2;
                if (cx > z.x && cx < z.x + z.width && cy > z.y && cy < z.y + z.height)
                    return {cx, cy, name: el.getAttribute('data-cname')};
            }
            return null;
        }""",
        {"x": z["x"], "y": z["y"], "width": z["w"], "height": z["h"]},
    )


def clear_zone(page):
    """Drag every circle whose center sits in the ＋ zone out to a free point."""
    for _ in range(8):
        z = zone_rect(page)
        hit = circle_in_zone(page, z) if z else None
        if not hit:
            return True
        free = find_free_point(page, 90)
        if free is None:
            return False
        c = page.locator(f".circle[data-cname='{hit['name']}']").bounding_box()
        mouse_drag(page, hit["cx"], hit["cy"], free["x"], free["y"], steps=16)
        page.wait_for_timeout(500)
    z = zone_rect(page)
    return circle_in_zone(page, z) is None


# ─────────────────────────────────────────────────────────────────────────────
def t1_pagination(page, t):
    print("T1 — pagination + folder view + A/B toggle (items 4 · 4b)")
    page.locator(f".circle[data-cname='{CIRCLE}']").click()
    page.wait_for_timeout(400)
    try:
        page.wait_for_selector(".panel .jobCard", timeout=10000)
    except Exception:
        pass
    panel = page.locator(".panel")
    if not t.ok(panel.is_visible(), "panel opens on the 9-job circle"):
        return

    # page 1 = EXACTLY 8 cards (2×4), even though the circle has 9 jobs
    n1 = panel.locator(".jobCard").count()
    t.ok(n1 == 8, f"page 1 shows exactly 8 cards (2×4) — got {n1} of {NJOBS}")
    pc = page.locator(".pCount")
    if t.ok(pc.count() >= 1, "header count label present (.pCount)"):
        t.ok("9 jobs" in pc.inner_text() and "1/2" in pc.inner_text(),
             f"header names the total + page (got {pc.inner_text()!r})")

    # pager: ‹ 1/2 ›
    pager = page.locator(".pager")
    if t.ok(pager.count() >= 1, "pager readout present in the header"):
        t.ok(pager.inner_text().strip() == "1/2", f"pager reads 1/2 (got {pager.inner_text().strip()!r})")
    prev = page.locator(".pgPrev")
    nxt = page.locator(".pgNext")
    if t.ok(prev.count() >= 1 and nxt.count() >= 1, "‹ prev / next › buttons present"):
        t.ok(prev.is_disabled(), "prev disabled on page 1")
        t.ok(nxt.is_enabled(), "next enabled (there is a page 2)")

        nxt.click()
        page.wait_for_timeout(400)
        n2 = panel.locator(".jobCard").count()
        t.ok(n2 == 1, f"page 2 holds the extra 1 card — got {n2}")
        if pager.count():
            t.ok(pager.inner_text().strip() == "2/2", f"pager reads 2/2 (got {pager.inner_text().strip()!r})")
        t.ok(nxt.is_disabled(), "next disabled on the last page")
        t.ok(prev.is_enabled(), "prev enabled on page 2")

        prev.click()
        page.wait_for_timeout(400)
        t.ok(panel.locator(".jobCard").count() == 8, "back on page 1 → 8 cards again")

    # ▦ folder view (mode B, the default) lists ALL jobs
    fb = page.locator(".folderBtn")
    if t.ok(fb.count() >= 1, "▦ folder-view button present (default mode B)"):
        t.ok("all jobs" in fb.inner_text(), f"button reads '▦ all jobs' (got {fb.inner_text()!r})")
        fb.click()
        page.wait_for_timeout(350)
        rows = page.locator(".fvRow").count()
        t.ok(rows == NJOBS, f"folder view lists all {NJOBS} jobs — got {rows}")
        if pc.count():
            t.ok("folder view" in pc.inner_text(), f"header switches to the folder state (got {pc.inner_text()!r})")
        t.ok("fan view" in fb.inner_text(), f"button toggles to '▦ fan view' (got {fb.inner_text()!r})")
        t.ok(panel.locator(".jobCard").count() == 0, "fan grid hidden while the folder view is open")
        fb.click()
        page.wait_for_timeout(350)
        t.ok(panel.locator(".jobCard").count() == 8, "back to the fan grid (8 cards) when the folder closes")

    # A/B toggle (mock set4b): A hides ▦ and closes an open folder view; B restores
    abA = page.locator(".abBtn", has_text="A · pager only")
    abB = page.locator(".abBtn", has_text="B · + folder view")
    if t.ok(abA.count() >= 1 and abB.count() >= 1, "A/B option toggle present in the hint bar"):
        def mode():
            return page.evaluate("() => JSON.parse(localStorage.getItem('dokkaebi_swarm_v2') || '{}').panelMode")

        fb = page.locator(".folderBtn")
        fb.click()  # open the folder view first — switching to A must close it
        page.wait_for_timeout(300)
        t.ok(page.locator(".fvRow").count() == NJOBS, "folder view open before the A switch (precondition)")
        abA.click()
        page.wait_for_timeout(300)
        t.ok(mode() == "A", f"mode A persisted (stored={mode()})")
        t.ok(page.locator(".folderBtn").count() == 0, "A hides the ▦ button")
        t.ok(page.locator(".fvRow").count() == 0, "A closes the open folder view")
        t.ok(panel.locator(".jobCard").count() == 8, "fan grid (page 1, 8 cards) restored under A")
        abB.click()
        page.wait_for_timeout(300)
        t.ok(mode() == "B", f"mode B persisted (stored={mode()})")
        t.ok(page.locator(".folderBtn").count() == 1, "B restores the ▦ button")
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)


# ─────────────────────────────────────────────────────────────────────────────
def t2_plus_no_go(page, t, token):
    print("T2 — ＋ no-go zone (item 4a)")
    z = zone_rect(page)
    if not t.ok(z is not None, "the ＋ button is measurable (zone derivable)"):
        return
    if not t.ok(clear_zone(page), "zone cleared of existing circles (precondition)"):
        return

    # a circle with a stored position: drag it back under the zone and settle
    name = CIRCLE
    c = page.locator(f".circle[data-cname='{name}']").bounding_box()
    if not t.ok(c is not None, f"fixture circle '{name}' is on the board"):
        return
    zx, zy = z["x"] + z["w"] / 2, z["y"] + z["h"] / 2
    cb = canvas_box(page)
    drop = (cb["x"] + zx, cb["y"] + zy)  # zone center, screen coords

    # manual drag so the mid-drag cue can be sampled
    page.mouse.move(c["x"] + c["width"] / 2, c["y"] + c["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(60)
    mid_op = None
    for i in range(1, 15):
        page.mouse.move(c["x"] + c["width"] / 2 + (drop[0] - c["x"] - c["width"] / 2) * i / 15,
                        c["y"] + c["height"] / 2 + (drop[1] - c["y"] - c["height"] / 2) * i / 15)
        page.wait_for_timeout(25)
        if i == 7:
            mid_op = page.evaluate("() => { const n = document.querySelector('#noGo'); return n ? getComputedStyle(n).opacity : null; }")
    page.wait_for_timeout(80)
    page.mouse.up()
    page.wait_for_timeout(600)

    t.ok(mid_op is not None, "#noGo cue element exists in the world layer")
    if mid_op is not None:
        t.ok(float(mid_op) > 0.5, f"＋ zone cue visible while the circle is dragged (opacity={mid_op})")
    rest_op = page.evaluate("() => { const n = document.querySelector('#noGo'); return n ? getComputedStyle(n).opacity : null; }")
    t.ok(rest_op is None or float(rest_op) < 0.2, f"＋ zone cue hidden at rest (opacity={rest_op})")

    # the push must have RENDERED: the circle relocated from the drop point and its
    # final center lands EXACTLY where the settle math says — the test mirrors the
    # app's own pipeline verbatim (mock layoutSettle order, repo pattern like T4/T5):
    #   committed pos (localStorage, post-drop) → resolveCollisions (48-iter pairwise,
    #   min=a.r+b.r+26) → pushOutOfPlus (P = zone's closest point to the PRE-push
    #   center; F = P + (r+10)·u; (1,0.6) nudge when the center sits inside).
    # The naive "r+10 from the zone's closest point to the FINAL center" check is
    # wrong: P is anchored to the pre-push center (which resolveCollisions already
    # moved), so on a corner-diagonal push the final center sits CLOSER than r+10 to
    # the zone (probe9: |F−P|=246=r+10 exact while d(F, closest(F))≈174). Radii use
    # circleRadius(job_count+shared_in) from the API — the DOM width is only ~1% exact
    # because of the rounded #zoomctl readout; the mirror reads the exact zoom/pan
    # from the world layer's transform instead.
    c2 = page.locator(f".circle[data-cname='{name}']").bounding_box()
    cx, cy = c2["x"] + c2["width"] / 2 - cb["x"], c2["y"] + c2["height"] / 2 - cb["y"]
    moved = math.hypot(cx - zx, cy - zy)
    t.ok(moved > 8, f"push rendered — circle relocated from the drop point (Δ={moved:.1f}px)")

    n_of = {}
    for p in (api(token, "GET", "/api/v1/projects") or {}).get("projects", []):
        n_of[p["name"]] = (p.get("job_count") or 0) + (p.get("shared_in_count") or 0)

    res = page.evaluate(
        """(args) => {
            const FIX = args.fix, nOf = args.nOf;
            // ── verbatim from web/lib/swarm.ts (circleRadius · defaultPos · resolveCollisions · pushOutOfPlus) ──
            const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
            const circleRadius = (n) => Math.min(236, Math.max(132, 118 + n * 14));
            const WORLD = { w: 1980, h: 1150 };
            const defaultPos = (i) => {
                const GA = 2.39996, r = 60 + Math.sqrt(i) * 165;
                return { x: WORLD.w / 2 + r * Math.cos(i * GA), y: WORLD.h / 2 + r * Math.sin(i * GA) };
            };
            const resolveCollisions = (cs) => {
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
                return list;
            };
            const pushOutOfPlus = (cs, zone) => {
                for (const c of cs) {
                    const px = clamp(c.x, zone.x, zone.x + zone.w), py = clamp(c.y, zone.y, zone.y + zone.h);
                    let dx = c.x - px, dy = c.y - py, d = Math.hypot(dx, dy);
                    const lim = c.r + 10;
                    if (d < lim) {
                        if (d < 0.01) { dx = 1; dy = 0.6; d = Math.hypot(dx, dy); }
                        const ux = dx / d, uy = dy / d;
                        c.x = px + ux * lim; c.y = py + uy * lim;
                    }
                }
                return cs;
            };
            // ── live inputs: the app's own data (zone rect + exact view + committed pos) ──
            const ng = document.querySelector('#noGo');
            const wl = ng ? ng.parentElement : null;   // world layer: translate(pan) scale(zoom)
            if (!wl) return null;
            const tf = wl.style.transform;             // "translate(Px, Py) scale(z)"
            const a1 = tf.indexOf('('), a2 = tf.indexOf(')');
            const pan = tf.slice(a1 + 1, a2).split(',').map((s) => parseFloat(s.trim()));
            const z1 = tf.indexOf('scale(') + 6, z2 = tf.indexOf(')', z1);
            const zoom = parseFloat(tf.slice(z1, z2));
            if (!Number.isFinite(zoom) || pan.length !== 2) return null;
            const pos = (JSON.parse(localStorage.getItem('dokkaebi_swarm_v2') || '{}').pos) || {};
            const names = Array.from(document.querySelectorAll('.circle')).map((el) => el.getAttribute('data-cname'));
            let list = names.map((nm, i) => {
                const p = pos[nm] || defaultPos(i);
                return { name: nm, x: p.x, y: p.y, r: circleRadius(nOf[nm] || 0) };
            });
            list = resolveCollisions(list);
            const zone = { x: parseFloat(ng.style.left), y: parseFloat(ng.style.top),
                           w: parseFloat(ng.style.width), h: parseFloat(ng.style.height) };
            pushOutOfPlus(list, zone);
            const f = list.find((c) => c.name === FIX);
            if (!f) return null;
            return {
                px: f.x * zoom + pan[0], py: f.y * zoom + pan[1],
                zone: { x: zone.x * zoom + pan[0], y: zone.y * zoom + pan[1], w: zone.w * zoom, h: zone.h * zoom },
            };
        }""",
        {"fix": CIRCLE, "nOf": n_of},
    )
    if not t.ok(res is not None, "settle pipeline is mirror-able (#noGo zone + world transform + committed pos)"):
        return
    zc = res["zone"]
    t.ok(not (zc["x"] < cx < zc["x"] + zc["w"] and zc["y"] < cy < zc["y"] + zc["h"]),
         "final center is OUTSIDE the ＋ zone rect")
    dm = math.hypot(cx - res["px"], cy - res["py"])
    t.ok(dm <= 3,
         f"final center matches the settle math verbatim (resolveCollisions→pushOutOfPlus) — Δ={dm:.2f}px screen")


# ─────────────────────────────────────────────────────────────────────────────
def main():
    from common import get_token

    t = T("P2 UI QoL")
    token = get_token()
    make_fixtures(token)
    pw, browser, page, errs = launch()
    try:
        open_swarm(page, wait_ms=1500)
        page.evaluate("localStorage.setItem('dokkaebi_swarm_v2', JSON.stringify({plusCorner:'tl'}))")
        page.reload(wait_until="networkidle", timeout=30000)
        try:
            page.wait_for_selector(".circle", timeout=15000)
        except Exception:
            pass
        page.wait_for_timeout(1500)
        t1_pagination(page, t)
        t2_plus_no_go(page, t, token)
        ne = [e for e in errs if "Failed to load resource" not in e]
        t.ok(not ne, f"no new console errors ({len(errs)} total)", str(ne[:3]))
    finally:
        browser.close()
        pw.stop()
    sys.exit(t.finish())


if __name__ == "__main__":
    main()
