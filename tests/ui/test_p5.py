"""P5 — D1 defect fix: job-card drag carries the mockup's animation (docs/ui-qol-defects-plan.md, D1).

Defect (user report 2026-11-26): "dragging job cards is missing the animation from the
mockup." Root cause: live cards used HTML5 DnD (draggable/onDragStart — SwarmView.tsx
:1180/:1483/:1620), so the browser rendered a STATIC screenshot ghost: no floating
clone, no tilt/shadow, source card at full opacity. The approved mockup
(index.html:135-137 CSS, :1160-1210 beginJobDrag) uses a POINTER model: a clone
follows the cursor at +14/+10 with rotate(1.5deg) + deep shadow while the source
sinks to opacity .3; <6px press = click (job detail).

Fix under test (approved 2026-11-26): replace HTML5 DnD with the mockup's pointer-drag
model (1:1 port), reusing ALL existing drop cues (dragJob/dragFrom/dragOver state →
drop ring, 60% ghosts, chip recede, feed line, panel hide). All three card sizes are
pointer sources: tray card, circle chip, panel review card.

  T1  lift + clone — pointerdown+move on a tray card raises a .dragging clone
      (position:fixed, rotate(1.5deg), shadow, opacity .95, follows pointer +14/+10)
      while the source sinks to ~0.3; a cancel restores the source, removes the clone,
      and moves nothing.
  T2  drop re-file — drag the tray job onto a circle → the job is filed (API check).
  T3  click parity — a <6px press on a card = job detail (popup /job/<id>) — unchanged
      by the transport swap (green before AND after the fix).
  T4  choreography — the open swarm-card hides while the job card is dragged and
      returns on cancel (same contract as P1 T4b, now driven by the pointer model).
  T5  chip source — a compact chip on a closed circle is a drag source (re-file A→B).
  T6  ＋ target — drop a chip on the ＋ button → create dialog opens pre-filled with
      the job; Esc cancels and the job stays where it was.

Fixtures: one throwaway job + two throwaway circles ("P5 Drag A"/"P5 Drag B") created
via the API, deleted at the end (archive gate → hard delete; the job returns to the
tray — same fixture precedent as test_p4). Real circles untouched.

Run:  python tests/ui/test_p5.py   (red until the fix lands, green after)
"""
import json
import sys
import urllib.request

from common import T, canvas_box, circles_of, find_free_point, launch, open_swarm  # noqa: E402

API = "http://localhost:8100"
NAME_A = "P5 Drag A"
NAME_B = "P5 Drag B"
TASK = "P5 drag fixture job"
Q = urllib.request.quote


def api(token, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        API + path,
        data=data,
        headers={"content-type": "application/json", "authorization": f"Bearer {token}"},
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw.decode()[:200]


def project_of(token, job_id):
    st, body = api(token, "GET", "/api/v1/jobs?limit=100")
    for j in (body or {}).get("jobs", []):
        if j.get("id") == job_id or j.get("job_id") == job_id:
            return j.get("project")
    return None


def make_fixtures(token):
    """Throwaway circles + one tray job (idempotent). Returns the job id."""
    for name in (NAME_A, NAME_B):
        st, _ = api(token, "GET", "/api/v1/projects/" + Q(name))
        if st != 200:
            st, body = api(token, "POST", "/api/v1/projects",
                           {"name": name, "kind": "project", "goal": "P5 drag test target"})
            assert st == 201, (st, body)
    st, body = api(token, "POST", "/api/v1/agents", {"name": "p5-drag", "provider": "custom"})
    aid = body["id"] if st in (200, 201) else None
    if not aid:
        st, body = api(token, "GET", "/api/v1/agents")
        aid = [a["id"] for a in body["agents"] if a["name"] == "p5-drag"][0]
    # a tray job (no project) — idempotent: reuse one already in the tray
    st, body = api(token, "GET", "/api/v1/jobs?limit=100")
    for j in (body or {}).get("jobs", []):
        if j.get("task") == TASK and not j.get("project"):
            return j.get("id") or j.get("job_id")
    st, body = api(token, "POST", "/api/v1/jobs",
                   {"agent_id": aid, "task": TASK, "work_type": "planning"})
    assert st == 201, (st, body)
    return body["id"]


def kill(token, name) -> None:
    api(token, "DELETE", "/api/v1/projects/" + Q(name))
    st, _ = api(token, "POST", "/api/v1/projects/" + Q(name) + "/archive", {})
    if st in (200, 204):
        api(token, "DELETE", "/api/v1/projects/" + Q(name))


def pointer_drag(page, card_sel: str, target, dist: int = 90, text: str | None = None) -> None:
    """Dispatch the pointer model: down on the card, stepped moves, up at the target.

    `text` pins the drag to the card whose text contains it — required when the
    tray holds other fixture jobs (P3/P4 runs leave theirs behind): "first card"
    grabbed whatever was newest, not the P5 fixture job (2026-11-26 P5 T2 failure)."""
    page.evaluate(
        """(args) => {
            const [sel, tx, ty, dist, text] = args;
            const els = [...document.querySelectorAll(sel)];
            const el = text ? els.find(d => d.textContent.includes(text)) : els[0];
            if (!el) throw new Error('card not found: ' + sel + (text ? ' with text ' + text : ''));
            const b = el.getBoundingClientRect();
            const x0 = b.x + b.width / 2, y0 = b.y + b.height / 2;
            const fire = (type, el2, cx, cy) => el2.dispatchEvent(new PointerEvent(type, {
                bubbles: true, cancelable: true, clientX: cx, clientY: cy,
                button: 0, buttons: 1, pointerId: 1, isPrimary: true,
            }));
            fire('pointerdown', el, x0, y0);
            const steps = 8;
            for (let i = 1; i <= steps; i++) {
                const cx = x0 + (tx - x0) * i / steps, cy = y0 + (ty - y0) * i / steps;
                fire('pointermove', window, cx, cy);
            }
            fire('pointerup', window, tx, ty);
        }""",
        [card_sel, target["x"], target["y"], dist, text],
    )
    page.wait_for_timeout(350)


def t1_lift_and_clone(page, t):
    print("T1 — drag raises the mockup's lift + floating clone (and a cancel restores)")
    card_sel = "aside .jobCard"
    page.evaluate(
        """() => {
            const el = document.querySelector('aside .jobCard');
            if (!el) throw new Error('no tray card');
            const b = el.getBoundingClientRect();
            const fire = (type, el2, cx, cy) => el2.dispatchEvent(new PointerEvent(type, {
                bubbles: true, cancelable: true, clientX: cx, clientY: cy,
                button: 0, buttons: 1, pointerId: 1, isPrimary: true,
            }));
            fire('pointerdown', el, b.x + b.width / 2, b.y + b.height / 2);
        }"""
    )
    page.wait_for_timeout(200)
    # move partway (past the 6px click threshold) toward the canvas middle
    cb = canvas_box(page)
    page.evaluate(
        """(p) => {
            window.dispatchEvent(new PointerEvent('pointermove', {
                bubbles: true, cancelable: true, clientX: p.x, clientY: p.y,
                pointerId: 1, isPrimary: true,
            }));
        }""",
        {"x": cb["x"] + cb["w"] / 2, "y": cb["y"] + 60},
    )
    page.wait_for_timeout(200)
    snap = page.evaluate(
        """() => {
            const clone = document.querySelector('.jobCard.dragging');
            const src = document.querySelector('aside .jobCard');
            if (!clone) return { clone: null };
            const cs = getComputedStyle(clone);
            const m = cs.transform && cs.transform !== 'none' ? cs.transform.match(/matrix\\(([^)]+)\\)/) : null;
            const vals = m ? m[1].split(',').map(parseFloat) : null;
            return {
                clone: {
                    pos: cs.position,
                    z: cs.zIndex,
                    opacity: cs.opacity,
                    shadow: cs.boxShadow,
                    pe: cs.pointerEvents,
                    tilt: vals ? { m12: vals[1], m21: vals[2] } : null,  // matrix(m11,m12,m21,m22,tx,ty): m21 = vals[2] = -sin(1.5°)
                },
                srcOpacity: src ? getComputedStyle(src).opacity : null,
            };
        }"""
    )
    c = snap.get("clone")
    if not t.ok(c is not None, "a .dragging clone is raised while the card is dragged (mockup beginJobDrag)"):
        page.evaluate("() => window.dispatchEvent(new PointerEvent('pointerup', {bubbles:true, cancelable:true, clientX:0, clientY:0, pointerId:1, isPrimary:true}))")
        return
    # rotate(1.5deg) → sin ≈ 0.0262
    tilt = c.get("tilt") or {}
    t.ok(c.get("pos") == "fixed" and str(c.get("pe")) == "none",
         f"clone is a fixed, non-interactive layer (position={c.get('pos')}, pointer-events={c.get('pe')})")
    t.ok(tilt.get("m12", 0) > 0.015 and tilt.get("m21", 0) < -0.015,
         f"clone carries the mockup's 1.5° tilt (matrix m12={tilt.get('m12')}, m21={tilt.get('m21')})")
    sh = c.get("shadow") or ""
    t.ok(sh != "none" and "px" in sh, f"clone carries the deep drop shadow ({sh})")
    t.ok(abs(float(c.get("opacity", 0)) - 0.95) < 0.06, f"clone at ~.95 opacity (got {c.get('opacity')})")
    t.ok(snap.get("srcOpacity") is not None and abs(float(snap["srcOpacity"]) - 0.3) < 0.08,
         f"source card sinks to ~.3 (mockup .lift; got {snap.get('srcOpacity')})")
    # clone tracks the pointer at +14/+10
    tr = page.evaluate("""() => { const el = document.querySelector('.jobCard.dragging'); if (!el) return null; const b = el.getBoundingClientRect(); return {x: b.x, y: b.y}; }""")
    cb = canvas_box(page)
    exp_x, exp_y = cb["x"] + cb["w"] / 2 + 14, cb["y"] + 60 + 10
    if tr:
        t.ok(abs(tr["x"] - exp_x) < 3 and abs(tr["y"] - exp_y) < 3,
             f"clone follows the pointer at +14/+10 (clone {tr['x']:.0f},{tr['y']:.0f} vs expected {exp_x:.0f},{exp_y:.0f})")
    # cancel over empty canvas → restored, nothing moved
    free = find_free_point(page, margin=80)
    page.evaluate(
        """(p) => { window.dispatchEvent(new PointerEvent('pointerup', {bubbles:true, cancelable:true, clientX:p.x, clientY:p.y, pointerId:1, isPrimary:true})); }""",
        {"x": free["x"], "y": free["y"]},
    )
    page.wait_for_timeout(300)
    after = page.evaluate(
        """() => ({
            clone: !!document.querySelector('.jobCard.dragging'),
            src: document.querySelector('aside .jobCard') ? getComputedStyle(document.querySelector('aside .jobCard')).opacity : null,
        })"""
    )
    t.ok(after["clone"] is False, "cancel removes the clone")
    t.ok(after["src"] is None or abs(float(after["src"]) - 1) < 0.08, f"source opacity restored (got {after['src']})")


def t2_drop_refiles(page, t, token, job_id):
    print("T2 — drop on a circle re-files the job")
    st = project_of(token, job_id)
    if not t.ok(st in (None, ""), f"precondition: job starts unsorted (project={st!r})"):
        return
    cs = circles_of(page)
    if not t.ok(NAME_A in cs, f"fixture circle '{NAME_A}' is on the board"):
        return
    c = cs[NAME_A]
    # pin the drag to the FIXTURE job's card (by task text) — the tray's first card
    # may be another suite's fixture job (P3/P4 leave theirs), and dropping the wrong
    # job would leave the fixture unfiled (T2 failure mode, 2026-11-26 regression)
    pointer_drag(page, "aside .jobCard", {"x": c["x"] + c["w"] / 2, "y": c["y"] + c["h"] / 2}, text=TASK)
    st = project_of(token, job_id)
    t.ok(st == NAME_A, f"job filed into '{NAME_A}' (got {st!r})")
    # drop cues cleaned up
    t.ok(page.evaluate("() => !document.querySelector('.jobCard.dragging')"), "clone removed after the drop")


def t3_click_opens_detail(page, t, job_id):
    print("T3 — click parity: a <6px press opens the job detail")
    pages_before = len(page.context.pages)
    page.evaluate(
        """(task) => {
            const el = [...document.querySelectorAll('aside .jobCard')].find(d => d.textContent.includes(task));
            if (!el) throw new Error('no tray card with the fixture task');
            const b = el.getBoundingClientRect();
            const x = b.x + b.width / 2, y = b.y + b.height / 2;
            const fire = (type, el2) => el2.dispatchEvent(new PointerEvent(type, {
                bubbles: true, cancelable: true, clientX: x, clientY: y,
                button: 0, buttons: 1, pointerId: 1, isPrimary: true,
            }));
            fire('pointerdown', el);
            fire('pointerup', window);
        }""",
        TASK,
    )
    page.wait_for_timeout(900)
    if t.ok(len(page.context.pages) > pages_before, "a new tab opened (job detail)"):
        newp = page.context.pages[-1]
        t.ok("/job/" in (newp.url or ""), f"the new tab is the job detail page ({newp.url})")
        newp.close()
    # and no clone lingered (it was a click, not a drag)
    t.ok(page.evaluate("() => !document.querySelector('.jobCard.dragging')"), "no clone lingers after a click")


def t4_panel_choreography(page, t):
    print("T4 — choreography: the swarm-card hides while the job card is dragged, returns on cancel")
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    page.locator(".circle[data-cname='Dokkaebi DEV']").click()
    page.wait_for_timeout(500)
    panel = page.locator(".panel")
    if not t.ok(panel.is_visible(), "precondition: panel open (Dokkaebi DEV)"):
        return
    # release point = a guaranteed-free canvas point (a circle would be a valid DROP
    # target — this test wants the CANCEL path)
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
            fire('pointerup', window, free.x, free.y);
            await wait(250);
            out.push('after=' + state());
            return out;
        }""",
        free,
    )
    t.ok("mid=hidden" in (log or [""]), f"panel hidden while the job card is dragged (log={log})")
    t.ok("after=shown" in (log or [""]) and panel.is_visible(),
         f"panel returns after the drag ends (cancel path) (log={log})")
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)


def t5_chip_source(page, t, token, job_id):
    print("T5 — chip source: a chip on a closed circle re-files to another circle")
    st = project_of(token, job_id)
    if not t.ok(st == NAME_A, f"precondition: job is in '{NAME_A}' (got {st!r})"):
        return
    cs = circles_of(page)
    if NAME_A not in cs or NAME_B not in cs:
        t.ok(False, "both fixture circles are on the board")
        return
    chip_sel = f".circle[data-cname='{NAME_A}'] .cursor-grab"
    n = page.evaluate("""(sel) => document.querySelectorAll(sel).length""", chip_sel)
    if not t.ok(n >= 1, f"chip visible on '{NAME_A}' ({n} found)"):
        return
    c = cs[NAME_B]
    pointer_drag(page, chip_sel, {"x": c["x"] + c["w"] / 2, "y": c["y"] + c["h"] / 2})
    st = project_of(token, job_id)
    t.ok(st == NAME_B, f"chip drag re-filed the job into '{NAME_B}' (got {st!r})")


def t6_plus_target(page, t, token, job_id):
    print("T6 — ＋ target: drop on the ＋ button opens the create dialog pre-filled; Esc cancels")
    st = project_of(token, job_id)
    if not t.ok(st == NAME_B, f"precondition: job is in '{NAME_B}' (got {st!r})"):
        return
    plus = page.evaluate("""() => { const el = document.querySelector('.plus'); if (!el) return null; const b = el.getBoundingClientRect(); return {x: b.x + b.width/2, y: b.y + b.height/2}; }""")
    if not t.ok(plus, "the ＋ button is on the canvas"):
        return
    chip_sel = f".circle[data-cname='{NAME_B}'] .cursor-grab"
    pointer_drag(page, chip_sel, plus)
    dlg = page.evaluate(
        """() => {
            const h = [...document.querySelectorAll('h3')].find(e => e.textContent.includes('create new project-swarm'));
            if (!h) return null;
            const input = h.closest('div')?.querySelector('input');
            return { open: true, name: input ? input.value : null };
        }"""
    )
    if not t.ok(dlg and dlg.get("open"), "create dialog opened on the ＋ drop"):
        return
    t.ok(dlg.get("name") == TASK, f"dialog pre-filled with the job's task (got {dlg.get('name')!r})")
    page.keyboard.press("Escape")
    page.wait_for_timeout(400)
    t.ok(page.evaluate("""() => ![...document.querySelectorAll('h3')].some(e => e.textContent.includes('create new project-swarm'))"""),
         "Esc closes the dialog (cancel path)")
    st = project_of(token, job_id)
    t.ok(st == NAME_B, f"job unchanged after the cancelled ＋ drop (got {st!r})")


def main():
    from common import get_token

    t = T("P5 UI QoL (D1 — pointer-drag animation, mockup 1:1)")
    token = get_token()
    try:
        kill(token, NAME_A)
        kill(token, NAME_B)
    except Exception:
        pass
    job_id = make_fixtures(token)
    pw, browser, page, errs = launch()
    try:
        open_swarm(page, wait_ms=1500)
        # order matters: T1/T3 need the job in the TRAY (T2 files it away); T5/T6 chain A→B→＋
        t1_lift_and_clone(page, t)
        t3_click_opens_detail(page, t, job_id)
        t4_panel_choreography(page, t)
        t2_drop_refiles(page, t, token, job_id)
        t5_chip_source(page, t, token, job_id)
        t6_plus_target(page, t, token, job_id)
        ne = [e for e in errs if "Failed to load resource" not in e]
        t.ok(not ne, f"no new console errors ({len(errs)} total)", str(ne[:3]))
    finally:
        browser.close()
        pw.stop()
    kill(token, NAME_A)
    kill(token, NAME_B)
    st, _ = api(token, "GET", "/api/v1/projects/" + Q(NAME_A))
    t.ok(st == 404, "cleanup — throwaway circles deleted")
    sys.exit(t.finish())


if __name__ == "__main__":
    main()
