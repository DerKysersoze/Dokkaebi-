"""Shared headless-browser harness for the Swarm UI (Playwright + system Edge).

Usage:  python tests/ui/test_p1.py   (each test file prints PASS/FAIL lines and
exits 1 on any failure — the red→green loop of the UI QoL build).

The live app is a `next start` (standalone) server on :3000; auth is a
`dokkaebi_token` in localStorage, issued by the API on :8100 (open signup).
The token is injected via add_init_script so it survives reloads.
"""
import json
import os
import sys
import urllib.request

# Windows consoles default to cp1252; test labels contain ＋/⠿/⇌ glyphs.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

WEB = os.environ.get("DOKKAEBI_WEB", "http://localhost:3000")
API = os.environ.get("DOKKAEBI_API", "http://localhost:8100")
USER = os.environ.get("DOKKAEBI_USER", "bionic")

# ---------------------------------------------------------------- token


def _post(path: str, body: dict | None, tok: str | None) -> dict:
    req = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"content-type": "application/json", **( {"X-Dokkaebi-Token": tok} if tok else {} )},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def _get(path: str, tok: str) -> dict:
    req = urllib.request.Request(API + path, headers={"X-Dokkaebi-Token": tok})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


# One live token per workspace (2026-11-28 token model): a valid token 409s on
# re-login, so the harness keeps the raw key it was issued and ROTATES to refresh
# the TTL between runs. The cache file lives next to this module (git-ignored).
_CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".token-cache")


def get_token(username: str = USER) -> str:
    os.makedirs(_CACHE_DIR, exist_ok=True)
    cache = os.path.join(_CACHE_DIR, f"token-{username}")
    if os.path.exists(cache):
        cached = open(cache, encoding="utf-8").read().strip()
        try:
            _get("/api/v1/users/me", cached)  # still valid → refresh its TTL via rotation
        except Exception:
            pass  # expired/revoked → fall through to a fresh login (purges the dead row)
        else:
            try:
                return _write_cache(cache, _post("/api/v1/tokens", None, cached)["token"])
            except Exception:
                return cached  # rotation blocked (shouldn't be) — the valid token still works
    # No usable cached key: login issues the workspace's one live token (fresh user,
    # or post-expiry). If a valid token exists that WE don't hold the key to, this
    # 409s — revoke it in the admin console first ("+ new token" rotates).
    return _write_cache(cache, _post("/api/v1/users", {"username": username}, None)["token"])


def _write_cache(path: str, tok: str) -> str:
    with open(path, "w", encoding="utf-8") as f:
        f.write(tok)
    return tok


# ---------------------------------------------------------------- results


class T:
    """Tiny PASS/FAIL collector (tests must stay dependency-free)."""

    def __init__(self, name: str):
        self.name = name
        self.passed = 0
        self.failed = 0
        self.errors: list[str] = []

    def ok(self, cond: bool, label: str, detail: str = "") -> bool:
        if cond:
            self.passed += 1
            print(f"  PASS  {label}")
            return True
        self.failed += 1
        self.errors.append(label)
        print(f"  FAIL  {label}  {detail}")
        return False

    def finish(self) -> int:
        print(f"\n{self.name}: {self.passed} passed, {self.failed} failed")
        if self.errors:
            print("  failing:", "; ".join(self.errors))
        return 1 if self.failed else 0


# ---------------------------------------------------------------- browser


def launch(viewport=(1280, 720)):
    """Start Playwright + Edge, return (pw, browser, page, console_errs)."""
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    browser = pw.chromium.launch(channel="msedge", headless=True)
    token = get_token()
    ctx = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]})
    ctx.add_init_script(f"localStorage.setItem('dokkaebi_token', {json.dumps(token)});")
    page = ctx.new_page()
    console_errs: list[str] = []
    page.on("console", lambda m: console_errs.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: console_errs.append(str(e)))
    return pw, browser, page, console_errs


def open_swarm(page, wait_ms: int = 2500) -> None:
    """Load the dashboard (swarm view is the default surface) and wait for circles."""
    page.goto(WEB + "/", wait_until="networkidle", timeout=30000)
    try:
        page.wait_for_selector(".circle", timeout=15000)
    except Exception:
        pass
    page.wait_for_timeout(wait_ms)


def circles_of(page) -> dict:
    """name -> bounding box (screen px) of every circle on the board."""
    return page.evaluate(
        """() => {
            const out = {};
            for (const el of document.querySelectorAll('.circle')) {
                const b = el.getBoundingClientRect();
                out[el.getAttribute('data-cname')] = {x: b.x, y: b.y, w: b.width, h: b.height};
            }
            return out;
        }"""
    )


def mouse_drag(page, x0, y0, x1, y1, steps: int = 12, hold_ms: int = 60) -> None:
    """Pointer down → stepped move → up (exercises the real 6px drag threshold)."""
    page.mouse.move(x0, y0)
    page.mouse.down()
    page.wait_for_timeout(hold_ms)
    for i in range(1, steps + 1):
        page.mouse.move(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
        page.wait_for_timeout(15)
    page.wait_for_timeout(hold_ms)
    page.mouse.up()


def canvas_box(page):
    """The canvas element (parent of #legend) bounding box."""
    return page.evaluate(
        """() => {
            const leg = document.querySelector('#legend');
            const c = leg && leg.parentElement;
            if (!c) return null;
            const b = c.getBoundingClientRect();
            return {x: b.x, y: b.y, w: b.width, h: b.height};
        }"""
    )


def zoom_pct(page) -> float:
    return page.evaluate(
        """() => {
            const z = document.querySelector('#zoomctl span');
            return z ? parseFloat(z.textContent) : NaN;
        }"""
    )


def find_free_point(page, margin: int = 60):
    """A canvas point clear of every circle (center dist > r + margin) and of the
    legend / zoomctl / ＋ corner zones — a safe merge-free drop target."""
    return page.evaluate(
        """(margin) => {
            const leg = document.querySelector('#legend');
            const zc = document.querySelector('#zoomctl');
            const c = leg && leg.parentElement;
            if (!c) return null;
            const cb = c.getBoundingClientRect();
            const zones = [
                leg ? leg.getBoundingClientRect() : null,
                zc ? zc.getBoundingClientRect() : null,
                {x: cb.x + 8, y: cb.y + 8, width: 92, height: 92},  // ＋ corner (TL)
                {x: cb.x + cb.width - 100, y: cb.y + 8, width: 92, height: 92},  // ＋ corner (TR)
            ].filter(Boolean);
            const circles = [...document.querySelectorAll('.circle')].map((el) => {
                const b = el.getBoundingClientRect();
                return {cx: b.x + b.width / 2, cy: b.y + b.height / 2, r: b.width / 2};
            });
            const clear = (gx, gy) =>
                circles.every((o) => Math.hypot(gx - o.cx, gy - o.cy) > o.r + margin) &&
                // margin doubles as the zone clearance: a circle DROPPED here extends r
                // (screen px) around the point, so the point must sit >= r from each zone
                zones.every((z) => gx + margin < z.x || gx - margin > z.x + z.width || gy + margin < z.y || gy - margin > z.y + z.height);
            for (let gx = cb.x + 40; gx < cb.x + cb.width - 40; gx += 20)
                for (let gy = cb.y + 40; gy < cb.y + cb.height - 40; gy += 20)
                    if (clear(gx, gy)) return {x: gx, y: gy};
            return null;
        }""",
        margin,
    )


if __name__ == "__main__":
    t = T("harness")
    pw, browser, page, errs = launch()
    try:
        open_swarm(page)
        cs = circles_of(page)
        t.ok(len(cs) >= 3, f"board rendered ({len(cs)} circles): {sorted(cs)}")
        t.ok(zoom_pct(page) > 0, f"zoom readout works: {zoom_pct(page)}%")
        print("  console errors:", errs or "none")
    finally:
        browser.close()
        pw.stop()
    sys.exit(t.finish())
