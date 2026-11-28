"""P3 MD work-log import (docs/session-capture.md; format spec: docs/md-worklog-format.md) —
parser unit tests + REST roundtrip, idempotency, status transitions, fingerprint safety.
"""

import time  # noqa: F401  (conftest fixture names reference it indirectly via other suites)

from core.worklog import (
    WorklogError,
    derive_session_id,
    entry_hash,
    parse_worklog,
)


def _drain_worker():
    """Drain the async embed/digest queue exactly like the worker does."""
    from worker import main as worker_main

    while worker_main.process_one():
        pass


# ------------------------------------------------------------------ fixtures (text)

DOC = """---
session_id: ws-retry-2026
client: aider
provider: openai
model: gpt-4o-mini
task: Fix flaky WebSocket reconnect
repo: github.com/acme/widget
branch: main
project: Widget
work_type: debug
---

# Reconnect storm

Intro prose — ignored by the importer (no bracketed tag).

## 2026-11-22 13:58 [user]
Why is my WebSocket dropping every minute?

## 2026-11-22 14:00 [assistant]
Suspect a missing reconnect backoff — checking the client loop.

## 2026-11-22T14:03 [progress]
Reproduced: drops after ~60s idle; a reconnect storm follows (14 sockets in 5s).

## [decision]
Exponential backoff with jitter, cap at 8s, reset on open.
"""


def _import(client, h, doc=DOC, source_file="ws-retry.md"):
    r = client.post(
        "/api/v1/worklogs", json={"content": doc, "source_file": source_file}, headers=h
    )
    assert r.status_code in (200, 201), r.text
    return r


# ------------------------------------------------------------------ parser (pure)

def test_parse_full_example():
    log = parse_worklog(DOC)

    fm = log.frontmatter
    assert fm["client"] == "aider" and fm["provider"] == "openai" and fm["model"] == "gpt-4o-mini"
    assert fm["task"].startswith("Fix flaky") and fm["project"] == "Widget" and fm["work_type"] == "debug"

    assert [e.tag for e in log.entries] == ["user", "assistant", "progress", "decision"]
    e_user, e_asst, e_prog, e_dec = log.entries
    assert (e_user.event_type, e_user.role) == ("message", "user")
    assert (e_asst.event_type, e_asst.role) == ("message", "assistant")
    assert e_prog.role is None and e_dec.role is None

    # text: stripped, multi-line safe; prose around entries never leaks in
    assert e_user.text == "Why is my WebSocket dropping every minute?"
    for e in log.entries:
        assert "Intro prose" not in e.text and "# Reconnect storm" not in e.text

    # timestamps: advisory, parsed best-effort to UTC; absent is fine
    assert e_user.ts.year == 2026 and e_user.ts.hour == 13 and e_user.ts.minute == 58
    assert e_prog.ts.hour == 14 and e_prog.ts.minute == 3
    assert e_dec.ts is None and e_dec.ts_raw is None


def test_untagged_headings_stay_prose():
    """`## Progress`-style section headers are common in human/weak-model files — they
    must never be misread as events. Only bracketed tags create entries."""
    doc = "---\nclient: aider\n---\n\n## Progress\nDid the thing.\n\n## [progress]\nLogged properly.\n"
    log = parse_worklog(doc)
    assert len(log.entries) == 1
    assert log.entries[0].tag == "progress" and log.entries[0].text == "Logged properly."


def test_unknown_tag_raises_with_line():
    doc = "---\nclient: aider\n---\n\n## [wibble]\nnope.\n"
    try:
        parse_worklog(doc)
        raise AssertionError("expected WorklogError")
    except WorklogError as e:
        assert "wibble" in str(e) and "progress" in str(e)  # message names the bad tag + valid ones
        assert e.line is not None


def test_entry_hash_content_only():
    a = entry_hash("message", "user", "hi")
    b = entry_hash("message", "assistant", "hi")   # same words, different speaker → distinct entries
    c = entry_hash("progress", None, "hi")          # ...and different type → distinct
    assert a != b and a != c and b != c
    assert a == entry_hash("message", "user", "hi")  # stable across calls


def test_timestamp_parsing_variants():
    log = parse_worklog(
        "---\nclient: x\n---\n"
        "\n## 2026-11-22T13:58:00Z [progress]\na\n"
        "\n## 2026-11-22 14:00+02:00 [progress]\nb\n"
        "\n## yesterday-ish [progress]\nc\n"
    )
    assert log.entries[0].ts.hour == 13 and log.entries[0].ts.minute == 58
    # offset-aware → normalized to UTC (14:00+02:00 = 12:00Z)
    assert log.entries[1].ts.hour == 12 and log.entries[1].ts.tzinfo is not None
    # unparseable timestamp never rejects the entry — it stays advisory
    assert log.entries[2].ts is None and log.entries[2].text == "c"


def test_derive_session_id_rules():
    assert derive_session_id("abc", "x.md") == "abc"  # explicit frontmatter wins
    h1 = derive_session_id(None, ".dokkaebi/sessions/ws-retry.md")
    h2 = derive_session_id("", ".dokkaebi/sessions/ws-retry.md")
    assert h1 == h2 and len(h1) == 16                 # same file → stable identity
    try:
        derive_session_id(None, "")
        raise AssertionError("expected WorklogError")
    except WorklogError as e:
        assert "session_id" in str(e)


# ------------------------------------------------------------------ REST roundtrip

def test_import_creates_job_flagged_imported(client, h):
    r = _import(client, h)
    body = r.json()
    assert r.status_code == 201 and body["created_job"] is True
    assert body["session_id"] == "ws-retry-2026"
    assert body["entries_in_file"] == 4 and body["imported_events"] == 4

    jid = body["job_id"]
    r = client.get(f"/api/v1/jobs/{jid}", headers=h)
    job = r.json()
    assert job["source"] == "imported"                  # P3 board flag (live jobs say "live")
    assert job["task"].startswith("Fix flaky")          # frontmatter task
    assert job["folder"] == "Widget"                    # frontmatter project → left rail
    assert job["agent"]["name"] == "aider" and job["agent"]["model"] == "gpt-4o-mini"

    evs = job["events"]
    assert evs[0]["type"] == "system"                   # standard intake event opens the stream
    by_seq = {e["seq"]: e for e in evs}
    seq2, seq3, seq4, seq5 = 2, 3, 4, 5
    assert by_seq[seq2]["type"] == "message" and by_seq[seq2]["data"]["role"] == "user"
    assert by_seq[seq3]["data"]["role"] == "assistant"
    assert by_seq[seq4]["type"] == "progress"
    assert by_seq[seq5]["type"] == "decision"
    # provenance travels with the event: content hash + client-claimed time when present
    assert len(by_seq[seq2]["data"]["worklog_entry"]) == 64
    assert by_seq[seq5]["data"].get("worklog_ts") is None   # the timestampless entry keeps no ts key

    r = client.get("/api/v1/jobs", headers=h)
    card = next(j for j in r.json()["jobs"] if j["id"] == jid)
    assert card["source"] == "imported"                 # flag on board cards too
    _drain_worker()


def test_reimport_is_noop_and_append_adds_exactly_one(client, h):
    first = _import(client, h).json()
    r = client.get(f"/api/v1/jobs/{first['job_id']}", headers=h)
    before = [e["text"] for e in r.json()["events"]]

    # unchanged file → total no-op (200, nothing imported, same timeline)
    again = _import(client, h).json()
    assert again["created_job"] is False and again["job_id"] == first["job_id"]
    assert again["imported_events"] == 0 and again["skipped_existing"] == 4
    r = client.get(f"/api/v1/jobs/{first['job_id']}", headers=h)
    assert [e["text"] for e in r.json()["events"]] == before

    # one new line at the end → exactly one new event, old ones untouched
    appended = DOC + "\n## 2026-11-22T15:00 [progress]\nShipped the backoff fix.\n"
    third = _import(client, h, doc=appended).json()
    assert third["created_job"] is False and third["job_id"] == first["job_id"]
    assert third["imported_events"] == 1 and third["skipped_existing"] == 4
    r = client.get(f"/api/v1/jobs/{first['job_id']}", headers=h)
    evs = r.json()["events"]
    assert len(evs) == len(before) + 1
    assert [e["text"] for e in evs[:-1]] == before      # append-only: nothing mutated
    assert evs[-1]["type"] == "progress" and evs[-1]["text"].startswith("Shipped")
    _drain_worker()


def test_completed_file_closes_job_and_closed_rejects_new(client, h):
    # single-line anchor — the fixture's line endings must not matter to this edit
    doc = DOC.replace("client: aider", "client: aider\nstatus: completed")
    r = client.post("/api/v1/worklogs", json={"content": doc, "source_file": "closed.md"}, headers=h)
    assert r.status_code == 201, r.text
    jid = r.json()["job_id"]

    r = client.get(f"/api/v1/jobs/{jid}", headers=h)
    assert r.json()["status"] == "completed"            # frontmatter intent applied at import

    # unchanged re-import of a closed job is still a no-op (idempotency beats lifecycle)
    r = client.post("/api/v1/worklogs", json={"content": doc, "source_file": "closed.md"}, headers=h)
    assert r.status_code == 200 and r.json()["imported_events"] == 0

    # ...but new work on a closed job is rejected (same rule as live job_log)
    extended = doc + "\n## [progress]\nLate addition.\n"
    r = client.post("/api/v1/worklogs", json={"content": extended, "source_file": "closed.md"}, headers=h)
    assert r.status_code == 409 and "new entry" in r.json()["detail"]
    _drain_worker()


def test_imported_messages_do_not_distort_fingerprint(client, h):
    chatty = """---
client: chatgpt-artifact
status: active
---

## [user]
Can you summarize this repo?

## [assistant]
Sure — scanning the top-level modules.

## [user]
And what would you change first?
"""
    r = client.post("/api/v1/worklogs", json={"content": chatty, "source_file": "chatty.md"}, headers=h)
    assert r.status_code == 201, r.text
    jid = r.json()["job_id"]

    # no frontmatter task and no H1 → the file stem becomes the job title
    r = client.get(f"/api/v1/jobs/{jid}", headers=h)
    assert r.json()["task"] == "chatty"

    # conversation mirrors never bump the workflow-shape fingerprint (P2 invariant)
    r = client.get(f"/api/v1/jobs/{jid}", headers=h)
    fp = [e["kind"] for e in r.json()["fingerprint"]]
    assert fp == ["intake"], f"imported mirrors leaked into the fingerprint: {fp}"

    # real work still classifies normally when it arrives via re-import
    with_work = chatty + "\n## [progress]\nRewrote the summary pass.\n"
    r = client.post("/api/v1/worklogs", json={"content": with_work, "source_file": "chatty.md"}, headers=h)
    assert r.status_code == 200 and r.json()["imported_events"] == 1, r.text
    r = client.get(f"/api/v1/jobs/{jid}", headers=h)
    fp = [e["kind"] for e in r.json()["fingerprint"]]
    assert fp == ["intake", "work"], f"expected intake+work after a real event: {fp}"
    _drain_worker()


def test_validation_errors(client, h):
    # no frontmatter at all → missing client identity
    r = client.post(
        "/api/v1/worklogs", json={"content": "## [progress]\nDid stuff.\n", "source_file": "anon.md"}, headers=h
    )
    assert r.status_code == 400 and "client" in r.json()["detail"]

    # frontmatter present but no stable identity possible → actionable message
    r = client.post(
        "/api/v1/worklogs", json={"content": "---\nclient: aider\n---\n\n## [progress]\nDid stuff.\n"}, headers=h
    )
    assert r.status_code == 400 and "session_id" in r.json()["detail"]

    # empty body → pydantic boundary (min_length)
    r = client.post("/api/v1/worklogs", json={"content": "", "source_file": "x.md"}, headers=h)
    assert r.status_code == 422

    # unknown status value → named valid set in the error
    bad = DOC.replace("work_type: debug", "status: maybe")
    r = client.post("/api/v1/worklogs", json={"content": bad, "source_file": "bad-status.md"}, headers=h)
    assert r.status_code == 400 and "'active', 'paused', 'completed', 'failed'" in r.json()["detail"]
