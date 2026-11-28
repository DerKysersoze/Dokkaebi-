"""P6 — D2 defect fix: board switch frames the shared WORLD (docs/ui-qol-defects-plan.md, D2).

Defect (user report 2026-11-26): "switch between the active/archived/delivered boards
the bubbles fill the screen." Root cause: switchBoard scheduled a fit that closed over
the PREVIOUS render's circles (stale closure, SwarmView.tsx:469-474 → doFit:299) —
each board showed the board you LEAVE's fit, and after a full cycle the Active board
sat at the sparse-board zoom (~100-120% → circles 264-557px = "filling the screen").

Fix under test (approved 2026-11-26): the three tabs are filters over ONE shared world
— switching tabs must not re-frame it. switchBoard now fits the UNION of all boards'
circles (board-independent: the shared settled pos map — see the worldCircles comment),
computed fresh in a post-commit [board] effect (kills the stale closure).

  T1  world framing — every tab holds the SAME zoom (±1% between tabs), including the
      EMPTY Delivered board (pre-fix it inherited the previous board's fit → 100%).
  T2  sane scale — after the cycle the Active board is back at a familiar fit (≤60%,
      within ±15% of boot — the world-union fit may differ slightly from the boot's
      current-board fit; pre-fix the cycle ended ~100-120%) and no circle dominates
      the canvas (pre-fix ~550px).
  T3  regression guard — boot fit still frames the CURRENT board on a fresh load
      (sane zoom + every active circle inside the canvas).
  T4  D3 (found while testing D2) — the world layer is CLIPPED to the canvas: in the
      pre-fix stale-fit state (delivered @100%, pan pushed world past the canvas edge)
      the world SVG overhung the header and blocked EVERY click on the page (stuck UI;
      elementFromPoint over the tab row returned the svg). The canvas div now carries
      `position:relative` (mock parity #canvas) so its overflow:hidden actually clips
      the absolute world layer.

Run:  python tests/ui/test_p6.py   (red until the fixes land, green after)
"""
import sys

from common import T, launch, open_swarm, zoom_pct  # noqa: E402


def click_tab(page, label: str) -> None:
    page.locator("header button", has_text=label).first.click()
    page.wait_for_timeout(500)  # post-commit effect → rAF fit → settle


def max_circle_px(page) -> float:
    return page.evaluate(
        """() => {
            let max = 0;
            for (const el of document.querySelectorAll('.circle')) {
                const b = el.getBoundingClientRect();
                max = Math.max(max, b.width, b.height);
            }
            return max;
        }"""
    )


def all_circles_in_canvas(page):
    return page.evaluate(
        """() => {
            const leg = document.querySelector('#legend');
            const cv = leg && leg.parentElement;
            if (!cv) return null;
            const cb = cv.getBoundingClientRect();
            for (const el of document.querySelectorAll('.circle')) {
                const b = el.getBoundingClientRect();
                if (b.x < cb.x - 2 || b.y < cb.y - 2
                 || b.x + b.width > cb.x + cb.width + 2 || b.y + b.height > cb.y + cb.height + 2)
                    return false;
            }
            return true;
        }"""
    )


def t1_world_framing(page, t):
    print("T1 — board switch frames the shared world (same zoom on every tab)")
    z0 = zoom_pct(page)
    if not t.ok(20 <= z0 <= 100, f"precondition: active board boots at a sane fit (got {z0}%)"):
        return
    # Full tab cycle. Pre-fix each tab showed the board you LEAVE's fit (delivered
    # inherited the archived board's 100-120% sparse fit); post-fix every tab holds
    # the identical world framing — the union is board-independent, so the zoom is
    # the same number on all three tabs.
    click_tab(page, "Archived swarms");  za = zoom_pct(page)
    click_tab(page, "Delivered swarms"); zd = zoom_pct(page)
    click_tab(page, "Active swarms");    za2 = zoom_pct(page)
    t.ok(abs(za - zd) <= 1,
         f"archived ({za}%) and delivered ({zd}%) hold the same world framing")
    t.ok(abs(zd - za2) <= 1,
         f"delivered ({zd}%) and active ({za2}%) hold the same world framing")
    t.ok(abs(za - za2) <= 1,
         f"active → archived → active framing is stable ({za2}% vs {za}%)")
    t.ok(abs(zd - z0) <= 15 and zd <= 60,
         f"empty Delivered board does NOT jump the view (held {zd}% vs boot {z0}% — pre-fix it took the previous board's 100% fit)")


def t2_sane_scale(page, t, z_boot: float):
    print("T2 — the cycle ends at a familiar scale (no 'bubbles fill the screen')")
    z = zoom_pct(page)
    t.ok(20 <= z <= 60,
         f"Active board after the tab cycle sits at a familiar fit (got {z}%; pre-fix the stale fits stacked up to ~100-120%)")
    t.ok(abs(z - z_boot) <= 0.15 * z_boot,
         f"final scale is familiar (got {z}%, boot {z_boot}% — the world-union fit may differ slightly from the boot's current-board fit; pre-fix the cycle ended at ~100-120%)")
    big = max_circle_px(page)
    t.ok(big <= 320,
         f"no circle dominates the canvas (largest is {big:.0f}px screen; pre-fix ~550px)")


def t3_boot_fit_frames_current_board(page, t):
    print("T3 — regression guard: boot fit still frames the current board on a fresh load")
    page.reload()
    page.wait_for_timeout(2500)
    z = zoom_pct(page)
    t.ok(20 <= z <= 60, f"boot zoom sane after reload (got {z}%)")
    vis = all_circles_in_canvas(page)
    t.ok(vis is True, "every active-board circle sits inside the canvas at boot (the board is framed)")


def t4_world_layer_clipped(page, t):
    print("T4 — D3: the world layer cannot overhang the header (canvas clip + non-blocking wires)")
    # Drive the board into a state where the world's extent crosses the canvas edge
    # (zoom in hard toward the top-left): pre-fix the unclipped world SVG then
    # overhung the header and elementFromPoint over the tab row returned the svg.
    page.locator("#zoomctl button", has_text="＋").first.click()
    page.locator("#zoomctl button", has_text="＋").first.click()
    page.locator("#zoomctl button", has_text="＋").first.click()
    page.wait_for_timeout(400)
    r = page.evaluate(
        """() => {
            const btn = [...document.querySelectorAll('header button')].find(b => b.textContent.includes('Active swarms'));
            if (!btn) return null;
            const b = btn.getBoundingClientRect();
            const el = document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2);
            return el ? el.tagName + (el.className && typeof el.className === 'string' ? '.' + el.className.split(' ')[0] : '') : 'null';
        }"""
    )
    t.ok(r is not None and not r.lower().startswith(("svg", "div.absolute")),
         f"the tab row is hit-testable (not covered by the world layer) at high zoom (element at tab center: {r})")
    # and the tab still works
    page.locator("header button", has_text="Archived swarms").first.click(timeout=8000)
    page.wait_for_timeout(400)
    active = page.evaluate(
        """() => {
            const on = [...document.querySelectorAll('header button')].find(
                b => b.textContent.startsWith('Archived swarms') && String(b.className).includes('bg-zinc-100'));
            return on ? on.textContent : 'not active';
        }"""
    )
    t.ok(active and "Archived swarms" in active, f"tab click lands (active tab: {active!r})")


def main():
    from common import get_token

    t = T("P6 UI QoL (D2 — board switch = world framing + D3 clip)")
    get_token()  # fail fast if the API is down
    pw, browser, page, errs = launch()
    z_boot = None
    try:
        open_swarm(page, wait_ms=1500)
        z_boot = zoom_pct(page)
        t1_world_framing(page, t)
        t2_sane_scale(page, t, z_boot)
        t3_boot_fit_frames_current_board(page, t)
        t4_world_layer_clipped(page, t)
        ne = [e for e in errs if "Failed to load resource" not in e]
        t.ok(not ne, f"no new console errors ({len(errs)} total)", str(ne[:3]))
    finally:
        browser.close()
        pw.stop()
    sys.exit(t.finish())


if __name__ == "__main__":
    main()
