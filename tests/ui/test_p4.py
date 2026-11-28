"""P4 — token honesty cue (docs/ui-qol-plan.md item 7-C), UI surface.

  T1  missing-data cue — a job whose counters were never written (DB default 0)
      must NOT render as "0→0 tok · $0.00" (that reads as "calculated zero").
      It renders the explicit cue `tokens: not reported ⓘ` (mockup tokLine,
      index.html:827-831), whose title names both write paths — the agent's
      job_status self-report and the gateway proxy.
  T2  reported path — once tokens_in/out are written (agent self-report via
      PATCH /jobs/{id}/status), the same card shows the real `X → Y tok · $Z`.

Fixtures: a throwaway "P4 Tok Cue" circle (1 job) created via the API and
deleted again at the end (archive gate → hard delete). Real circles untouched.

Run:  python tests/ui/test_p4.py   (red until the build lands, green after)
"""
import json
import sys
import urllib.request

from common import T, launch, open_swarm  # noqa: E402

NAME = "P4 Tok Cue"
TASK = "P4 token cue job"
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

    Reuse-first: a hard-deleted project sends its jobs back to the unsorted tray
    (project=None — core/projects.delete_project) and there is no job-delete
    endpoint, so a prior run's card survives in the tray. The old check only
    looked at jobs filed under the (re-created) project and missed them, minting
    a fresh 'P4 token cue job' every run. Mirrors test_p5's tray-reuse.

    The card's token counters are reset to the never-written state so T1 sees the
    'tokens: not reported' cue — a reused card carries the prior run's T2 numbers,
    and the cue fires when tokens_in == 0 AND tokens_out == 0 (SwarmView.tsx)."""
    st, _ = api(token, "GET", "/api/v1/projects/" + Q(NAME))
    if st != 200:
        st, body = api(token, "POST", "/api/v1/projects",
                       {"name": NAME, "kind": "project", "goal": "P4 token-cue test target"})
        assert st == 201, (st, body)
    st, body = api(token, "POST", "/api/v1/agents", {"name": "p4-tok-cue", "provider": "custom"})
    aid = body["id"] if st in (200, 201) else None
    if not aid:
        st, body = api(token, "GET", "/api/v1/agents")
        aid = [a["id"] for a in body["agents"] if a["name"] == "p4-tok-cue"][0]
    job_id = None
    # 1) already filed in the circle? reuse it
    st, body = api(token, "GET", "/api/v1/projects/" + Q(NAME))
    for j in (body.get("jobs") or []):
        if j.get("task") == TASK:
            job_id = j.get("job_id") or j.get("id")

    # 2) orphaned card from a previous run (in the tray, project=None) — re-file
    #    it into the circle rather than minting a new card each run
    if job_id is None:
        st, body = api(token, "GET", "/api/v1/jobs?limit=100")
        for j in (body or {}).get("jobs", []):
            if j.get("task") != TASK or j.get("project"):
                continue
            jid = j.get("id") or j.get("job_id")
            st, _ = api(token, "POST", f"/api/v1/jobs/{jid}/move", {"project": NAME})
            if st in (200, 204):
                job_id = jid
                break

    # 3) no reusable card — create one, filed in the circle
    if job_id is None:
        st, body = api(token, "POST", "/api/v1/jobs",
                       {"agent_id": aid, "task": TASK, "work_type": "planning", "project": NAME})
        assert st == 201, (st, body)
        job_id = body["id"]

    # reset counters to the never-written state (T1 needs the 'not reported' cue;
    # a reused card otherwise carries the prior run's T2 numbers)
    api(token, "PATCH", f"/api/v1/jobs/{job_id}/status",
        {"tokens_in": 0, "tokens_out": 0, "cost_usd": 0})
    return job_id


def kill(token, name) -> None:
    """Archive-gate → hard delete (idempotent)."""
    api(token, "DELETE", "/api/v1/projects/" + Q(name))
    st, _ = api(token, "POST", "/api/v1/projects/" + Q(name) + "/archive", {})
    if st in (200, 204):
        api(token, "DELETE", "/api/v1/projects/" + Q(name))


def footer_text(page, job8: str) -> str:
    """The review card's footer line (the border-t row holding `job·<id8>`)."""
    return page.evaluate(
        """(id8) => {
          const all = Array.from(document.querySelectorAll('div'));
          const cands = all.filter(d => String(d.className).includes('border-t') && d.textContent.includes('job·' + id8));
          return cands.length ? cands[cands.length - 1].textContent : '';
        }""",
        job8,
    )


# ─────────────────────────────────────────────────────────────────────────────
def t1_missing_data_cue(page, t, job_id):
    print("T1 — missing-data cue: 'no data' ≠ 'zero'")
    job8 = job_id[:8]
    circ = page.locator(f".circle[data-cname='{NAME}']")
    if not t.ok(circ.count() == 1, "fixture circle is on the board"):
        return
    circ.click()
    page.wait_for_timeout(600)
    ft = footer_text(page, job8)
    if not t.ok(ft, "review card footer is visible for the fixture job"):
        return
    t.ok("tokens: not reported" in ft, f"never-written counters render the explicit cue (got {ft!r})")
    t.ok("ⓘ" in ft, "the cue carries the ⓘ info glyph")
    t.ok("0→0" not in ft, "the 'calculated zero' 0→0 reading is gone")
    title = page.evaluate(
        """() => {
          const s = Array.from(document.querySelectorAll('span')).find(e => e.textContent.includes('tokens: not reported'));
          return s ? (s.getAttribute('title') || '') : '';
        }"""
    )
    t.ok("job_status" in title and "gateway" in title,
         "the ⓘ title names both write paths (agent self-report + gateway proxy)")
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)


# ─────────────────────────────────────────────────────────────────────────────
def t2_reported_path(page, t, token, job_id):
    print("T2 — reported path: real numbers once the agent self-reports")
    job8 = job_id[:8]
    st, body = api(token, "PATCH", f"/api/v1/jobs/{job_id}/status",
                   {"tokens_in": 1200, "tokens_out": 3400, "cost_usd": 0.42})
    if not t.ok(st == 200, "PATCH /status writes the counters (agent self-report path)"):
        return
    page.reload()
    page.wait_for_timeout(1500)
    page.locator(f".circle[data-cname='{NAME}']").click()
    page.wait_for_timeout(600)
    ft = footer_text(page, job8)
    t.ok("1.2k → 3.4k tok · $0.42" in ft, f"reported counters render the real line (got {ft!r})")
    t.ok("not reported" not in ft, "the missing-data cue is gone once data exists")
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)


# ─────────────────────────────────────────────────────────────────────────────
def main():
    from common import get_token

    t = T("P4 UI QoL (token cue)")
    token = get_token()
    # idempotent start — clear throwaway leftovers from a previously interrupted run
    try:
        kill(token, NAME)
    except Exception:
        pass  # already gone (404)
    job_id = make_fixtures(token)
    pw, browser, page, errs = launch()
    try:
        open_swarm(page, wait_ms=1500)
        t1_missing_data_cue(page, t, job_id)
        t2_reported_path(page, t, token, job_id)
        ne = [e for e in errs if "Failed to load resource" not in e]
        t.ok(not ne, f"no new console errors ({len(errs)} total)", str(ne[:3]))
        kill(token, NAME)
        st, _ = api(token, "GET", "/api/v1/projects/" + Q(NAME))
        t.ok(st == 404, "cleanup — throwaway circle deleted")
    finally:
        browser.close()
        pw.stop()
    sys.exit(t.finish())


if __name__ == "__main__":
    main()
