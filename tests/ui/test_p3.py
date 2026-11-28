"""P3 — rename circle (docs/ui-qol-plan.md item 1), UI surface.

  T1  ✎ rename in the selected circle's action row (mockup Q1): dialog opens
      pre-filled, Enter/commit renames — the circle's LABEL updates in place,
      the old name is gone, the job's assignment key + audit row followed
      (server cascade), toast confirms.
  T2  details-modal twin — a rename row above goal, same edit pattern as
      GoalEdit (one code path, two entry points); committing there also
      re-keys the open surfaces and grows the audit history.
  T3  guard cues — collision → 409 toast, reserved 'unsorted' → 409 toast,
      circle untouched either way.

Fixtures: a throwaway "P3 Rename UI" circle (1 job) created via the API and
deleted again at the end — the user's real circles are never mutated.

Run:  python tests/ui/test_p3.py   (red until the build lands, green after)
"""
import json
import sys
import urllib.request

from common import T, launch, open_swarm  # noqa: E402

OLD = "P3 Rename UI"
NEW = "P3 Renamed"
FINAL = "P3 Final"
Q = urllib.request.quote


def api(token, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        "http://localhost:8100" + path,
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


def make_fixtures(token) -> str:
    """Throwaway circle with exactly 1 job (idempotent) → returns the job id.

    Reuse-first: a hard-deleted project sends its jobs back to the unsorted
    tray (project=None — core/projects.delete_project) and there is no job-delete
    endpoint, so a prior run's card survives in the tray. The old check only
    looked at jobs filed under the (re-created) circle and missed them, minting
    a fresh 'P3 rename job' every run. Mirrors test_p4/test_p5's tray-reuse."""
    st, _ = api(token, "GET", "/api/v1/projects/" + Q(OLD))
    if st != 200:
        st, body = api(token, "POST", "/api/v1/projects",
                       {"name": OLD, "kind": "project", "goal": "P3 rename UI test target"})
        assert st == 201, (st, body)
    st, body = api(token, "POST", "/api/v1/agents", {"name": "p3-rename-ui", "provider": "custom"})
    if st in (200, 201):
        aid = body["id"]
    else:
        st, body = api(token, "GET", "/api/v1/agents")
        aid = [a["id"] for a in body["agents"] if a["name"] == "p3-rename-ui"][0]
    # 1) already filed in the circle? reuse it
    st, body = api(token, "GET", "/api/v1/projects/" + Q(OLD))
    for j in (body.get("jobs") or []):
        if j.get("task") == "P3 rename job":
            return j.get("job_id") or j.get("id")

    # 2) orphaned card from a previous run (in the tray, project=None) — re-file
    st, body = api(token, "GET", "/api/v1/jobs?limit=100")
    for j in (body or {}).get("jobs", []):
        if j.get("task") != "P3 rename job" or j.get("project"):
            continue
        jid = j.get("id") or j.get("job_id")
        st, _ = api(token, "POST", f"/api/v1/jobs/{jid}/move", {"project": OLD})
        if st in (200, 204):
            return jid

    # 3) no reusable card — create one, filed in the circle
    st, body = api(token, "POST", "/api/v1/jobs",
                   {"agent_id": aid, "task": "P3 rename job", "work_type": "planning", "project": OLD})
    assert st == 201, st
    return body["id"]


def kill(token, name) -> None:
    """Archive-gate → hard delete (idempotent)."""
    api(token, "DELETE", "/api/v1/projects/" + Q(name))
    st, _ = api(token, "POST", "/api/v1/projects/" + Q(name) + "/archive", {})
    if st in (200, 204):
        api(token, "DELETE", "/api/v1/projects/" + Q(name))


def toast_text(page) -> str:
    return page.evaluate(
        "() => Array.from(document.querySelectorAll('.fixed.bottom-16 span.min-w-0')).map(e => e.textContent).join(' | ')"
    )


# ─────────────────────────────────────────────────────────────────────────────
def t1_action_row_rename(page, t, token, job_id):
    print("T1 — ✎ rename in the action row (item 1)")
    circ = page.locator(f".circle[data-cname='{OLD}']")
    if not t.ok(circ.count() == 1, f"fixture circle '{OLD}' is on the board"):
        return
    circ.click()
    page.wait_for_timeout(500)

    # the action row appears on the selected circle (details/report already there)
    if not t.ok(page.locator("[data-act='details']").count() >= 1, "action row visible on the selected circle"):
        return
    rn = page.locator("[data-act='rename']")
    if not t.ok(rn.count() >= 1, "✎ rename button in the action row (same family as details/report)"):
        return
    t.ok("✎ rename" in rn.first.inner_text(), f"button reads '✎ rename' (got {rn.first.inner_text()!r})")

    rn.first.click()
    page.wait_for_timeout(350)
    dlg = page.locator(".renameDlg")
    if not t.ok(dlg.count() == 1, "rename dialog opens"):
        return
    inp = dlg.locator("input")
    t.ok(inp.input_value() == OLD, f"dialog pre-filled with the current name (got {inp.input_value()!r})")
    body = dlg.inner_text()
    t.ok("audit trail" in body and "history" in body, "dialog names the audit-trail result (action → result cue)")

    # commit with Enter (mockup: Enter commits)
    inp.fill(NEW)
    inp.press("Enter")
    page.wait_for_timeout(900)

    t.ok(dlg.count() == 0, "dialog closed after commit")
    t.ok(page.locator(f".circle[data-cname='{OLD}']").count() == 0, "old circle label is gone")
    t.ok(page.locator(f".circle[data-cname='{NEW}']").count() == 1, "new circle label rendered in place")
    tt = toast_text(page)
    t.ok(f"renamed “{OLD}” → “{NEW}”" in tt, f"toast confirms the rename (got {tt!r})")

    # server-side: cascade + audit (the UI commit hit the real PATCH)
    st, body = api(token, "GET", "/api/v1/projects/" + Q(NEW))
    if t.ok(st == 200, "API resolves the new name"):
        t.ok(body["rename_history"][0]["from"] == OLD and body["rename_history"][0]["to"] == NEW,
             "audit row written (from/to)")
        st2, _ = api(token, "GET", "/api/v1/projects/" + Q(OLD))
        t.ok(st2 == 404, "old name is 404")
    # check OUR job by its unique id (task-name search is ambiguous while orphan
    # duplicates from prior runs sit in the tray)
    st, body = api(token, "GET", "/api/v1/jobs?limit=200")
    job = next((j for j in (body or {}).get("jobs", []) if (j.get("id") or j.get("job_id")) == job_id), None)
    t.ok(job is not None and job.get("project") == NEW, f"the job's assignment key followed (got {job.get('project') if job else None!r})")
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)


# ─────────────────────────────────────────────────────────────────────────────
def t2_details_modal_twin(page, t, token):
    print("T2 — details-modal rename twin (one code path, two entry points)")
    circ = page.locator(f".circle[data-cname='{NEW}']")
    circ.click()
    page.wait_for_timeout(500)
    page.locator("[data-act='details']").first.click()
    page.wait_for_timeout(450)
    modal = page.locator(".detModal")
    if not t.ok(modal.count() == 1, "details modal opens"):
        return
    row = modal.locator(".nameEditRow")
    if not t.ok(row.count() >= 1, "details modal has the rename row (above goal)"):
        return
    inp = row.locator("input")
    t.ok(inp.input_value() == NEW, f"twin pre-filled with the current name (got {inp.input_value()!r})")

    inp.fill(FINAL)
    row.locator("button").last.click()
    page.wait_for_timeout(900)
    t.ok(page.locator(f".circle[data-cname='{FINAL}']").count() == 1, "circle label updated from the twin")
    t.ok(modal.count() == 1 and FINAL in modal.locator("h3").inner_text(), "open modal re-keyed to the new name")
    st, body = api(token, "GET", "/api/v1/projects/" + Q(FINAL))
    if t.ok(st == 200, "API resolves the final name"):
        hist = body["rename_history"]
        t.ok(len(hist) == 2, f"audit history accumulated (got {len(hist)} rows)")
        t.ok(hist[0]["to"] == NEW and hist[1]["to"] == FINAL, "history order from→to chain intact")
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)


# ─────────────────────────────────────────────────────────────────────────────
def t3_guard_cues(page, t, token):
    print("T3 — guard cues (409 collision + reserved name)")
    circ = page.locator(f".circle[data-cname='{FINAL}']")
    circ.click()
    page.wait_for_timeout(500)
    page.locator("[data-act='rename']").first.click()
    page.wait_for_timeout(350)
    dlg = page.locator(".renameDlg")
    inp = dlg.locator("input")

    # collision with an existing circle (the real "UI QOL" project — untouched)
    inp.fill("UI QOL")
    dlg.locator("[data-go]").click()
    page.wait_for_timeout(800)
    tt = toast_text(page)
    t.ok("409" in tt and "project exists" in tt, f"collision → 409 cue (got {tt!r})")
    t.ok(page.locator(f".circle[data-cname='{FINAL}']").count() == 1, "circle untouched by the rejected rename")
    t.ok(dlg.count() == 1, "dialog stays open for a retry (no silent close)")

    # reserved name
    inp.fill("unsorted")
    dlg.locator("[data-go]").click()
    page.wait_for_timeout(800)
    tt = toast_text(page)
    t.ok("409" in tt and "reserved" in tt, f"reserved 'unsorted' → 409 cue (got {tt!r})")
    t.ok(page.locator(f".circle[data-cname='{FINAL}']").count() == 1, "circle untouched by the reserved-name attempt")

    # a valid rename from the still-open dialog works (no stale state)
    inp.fill("P3 Final2")
    dlg.locator("[data-go]").click()
    page.wait_for_timeout(900)
    t.ok(page.locator(".circle[data-cname='P3 Final2']").count() == 1, "dialog still commits a valid rename")
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    FINAL2 = "P3 Final2"
    kill(token, FINAL2)
    st, _ = api(token, "GET", "/api/v1/projects/" + Q("P3 Final2"))
    t.ok(st == 404, "cleanup — throwaway circle deleted")


# ─────────────────────────────────────────────────────────────────────────────
def main():
    from common import get_token

    t = T("P3 UI QoL (rename)")
    token = get_token()
    # idempotent start — clear throwaway leftovers from a previously interrupted run
    for leftover in (NEW, FINAL, "P3 Final2"):
        try:
            kill(token, leftover)
        except Exception:
            pass  # already gone (404)
    job_id = make_fixtures(token)
    pw, browser, page, errs = launch()
    try:
        open_swarm(page, wait_ms=1500)
        t1_action_row_rename(page, t, token, job_id)
        t2_details_modal_twin(page, t, token)
        t3_guard_cues(page, t, token)
        ne = [e for e in errs if "Failed to load resource" not in e]
        t.ok(not ne, f"no new console errors ({len(errs)} total)", str(ne[:3]))
    finally:
        browser.close()
        pw.stop()
    sys.exit(t.finish())


if __name__ == "__main__":
    main()
