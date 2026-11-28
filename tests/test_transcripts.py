"""P5 transcript import (docs/session-capture.md; mapping in docs/transcript-importers.md) —
Claude Code JSONL parser unit tests + REST roundtrip through the shared ingestion core.
Fixture is modeled on real Claude Code 2.x session records (queue-operation noise,
ai-title, thinking blocks, tool_use/tool_result pairs, repeated identical calls).
"""

import hashlib
import json as _json
from datetime import datetime, timezone

from core.transcripts import parse_transcript
from core.worklog import WorklogError


def _line(obj) -> str:
    import json

    return json.dumps(obj)


RECORDS = [
    {"type": "queue-operation", "operation": "enqueue", "timestamp": "2026-04-03T20:07:58.263Z", "sessionId": "sid-1"},
    {
        "parentUuid": None, "isSidechain": False, "promptId": "p1", "type": "user",
        "uuid": "u-rec-1", "timestamp": "2026-04-03T20:07:58.300Z", "sessionId": "sid-1",
        "cwd": "d:\\proj\\cs2viewer_claude", "gitBranch": "main",
        "message": {"role": "user", "content": [
            {"type": "text", "text": "<ide_opened_file>noise</ide_opened_file>"},
            {"type": "text", "text": "Remove the debug logging left in MapView.jsx."},
        ]},
    },
    {"type": "ai-title", "sessionId": "sid-1", "aiTitle": "Refactor code and remove unused logging"},
    {
        "parentUuid": "u-rec-1", "isSidechain": False,
        "message": {"model": "claude-sonnet-4-6", "id": "msg-1", "role": "assistant", "content": [
            {"type": "thinking", "thinking": "internal reasoning — must not be imported"},
            {"type": "text", "text": "I will find and remove leftover debug logging."},
        ]},
        "uuid": "a-rec-1", "timestamp": "2026-04-03T20:08:00.000Z", "sessionId": "sid-1",
    },
    {
        "parentUuid": "a-rec-1", "isSidechain": False,
        "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "t-1", "name": "Grep", "input": {"pattern": "console.log", "path": "frontend/src"}},
        ]},
        "uuid": "a-rec-2", "timestamp": "2026-04-03T20:08:05.000Z",
    },
    {
        "parentUuid": "a-rec-2", "isSidechain": False, "type": "user", "uuid": "u-rec-2",
        "timestamp": "2026-04-03T20:08:06.000Z",
        "message": {"role": "user", "content": [
            {"tool_use_id": "t-1", "type": "tool_result", "content": [{"type": "text", "text": "MapView.jsx:203: console.log(...)"}]},
        ]},
    },
    # the SAME tool call again — legitimate repeat, must survive dedupe (salted hashes)
    {
        "parentUuid": "u-rec-2", "isSidechain": False,
        "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "t-2", "name": "Grep", "input": {"pattern": "console.log", "path": "frontend/src"}},
        ]},
        "uuid": "a-rec-3", "timestamp": "2026-04-03T20:08:10.000Z",
    },
    {
        "parentUuid": "a-rec-3", "isSidechain": False, "type": "user", "uuid": "u-rec-3",
        "timestamp": "2026-04-03T20:08:11.000Z",
        "message": {"role": "user", "content": [
            {"tool_use_id": "t-2", "type": "tool_result", "is_error": True, "content": "ENOENT: no such file"},
        ]},
    },
    {"type": "queue-operation", "operation": "dequeue", "timestamp": "2026-04-03T20:09:00.000Z", "sessionId": "sid-1"},
]

FIXTURE = "\n".join(_line(r) for r in RECORDS) + "\n"


def _drain_worker():
    from worker import main as worker_main

    while worker_main.process_one():
        pass


# ------------------------------------------------------------------ parser (pure)

def test_claude_code_parser_mapping():
    log = parse_transcript("claude-code-jsonl", FIXTURE)

    fm = log.frontmatter
    assert fm["client"] == "claude-code" and fm["provider"] == "anthropic"
    assert fm["model"] == "claude-sonnet-4-6"
    assert fm["task"] == "Refactor code and remove unused logging"   # ai-title wins
    assert fm["repo"] == "cs2viewer_claude"                          # basename of cwd (Windows path)
    assert fm["branch"] == "main" and fm["session_id"] == "sid-1"

    evs = log.entries
    assert [(e.event_type, e.role) for e in evs] == [
        ("message", "user"),          # IDE injection wrapper dropped, real prompt kept
        ("message", "assistant"),     # thinking block skipped on purpose
        ("tool_call", None),
        ("note", None),               # successful result → note
        ("tool_call", None),          # identical repeat — distinct salt, kept
        ("error", None),              # is_error → blocker-grade event
    ]
    assert evs[0].text == "Remove the debug logging left in MapView.jsx."
    assert "noise" not in evs[0].text and "internal reasoning" not in "".join(e.text for e in evs)
    assert evs[2].text.startswith("Grep: ") and evs[2].data["tool"] == "Grep"
    assert evs[3].text.startswith("[result] Grep result:")            # tool name resolved via id
    assert evs[5].text.startswith("[error] Grep result:")

    # salts are stable per occurrence (record uuid + ordinal) → re-import no-op, repeats distinct
    assert evs[2].hash != evs[4].hash
    assert evs[2].salt == "a-rec-2:0" and evs[4].salt == "a-rec-3:0"


def test_parser_edge_cases():
    # malformed line (crash-torn write) is skipped, never fatal
    log = parse_transcript("claude-code-jsonl", FIXTURE + '{"type":"user","message":{"broken\n')
    assert len(log.entries) == 6

    # empty file → clear error
    try:
        parse_transcript("claude-code-jsonl", "   \n")
        raise AssertionError("expected WorklogError")
    except WorklogError as e:
        assert "empty" in str(e)

    # noise-only file (no user/assistant records) → actionable error, not an empty job
    try:
        parse_transcript("claude-code-jsonl", '{"type":"queue-operation","operation":"enqueue"}\n')
        raise AssertionError("expected WorklogError")
    except WorklogError as e:
        assert "no importable messages" in str(e)

    # unknown format → names the valid set
    try:
        parse_transcript("carrier-pigeon", FIXTURE)
        raise AssertionError("expected WorklogError")
    except WorklogError as e:
        assert "claude-code-jsonl" in str(e)


# ------------------------------------------------------------------ REST roundtrip (shared ingestion core)

def test_transcript_roundtrip_flagged_imported(client, h):
    r = client.post(
        "/api/v1/transcripts",
        json={"format": "claude-code-jsonl", "content": FIXTURE, "source_file": ".claude/projects/x/sid-1.jsonl"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["created_job"] is True and body["session_id"] == "sid-1"
    assert body["entries_in_file"] == 6 and body["imported_events"] == 6

    jid = body["job_id"]
    r = client.get(f"/api/v1/jobs/{jid}", headers=h)
    job = r.json()
    assert job["source"] == "imported"                    # same P3 board flag — one ingestion story
    assert job["task"] == "Refactor code and remove unused logging"
    assert job["agent"]["name"] == "claude-code" and job["agent"]["model"] == "claude-sonnet-4-6"
    assert job["folder"] == "cs2viewer_claude"            # repo basename → left rail

    evs = {e["seq"]: e for e in job["events"]}
    types = [job["events"][i]["type"] for i in range(1, 7)]   # seq 0 is the intake system event
    assert types == ["message", "message", "tool_call", "note", "tool_call", "error"]
    assert evs[2]["data"]["role"] == "user" and evs[3]["data"]["role"] == "assistant"
    assert evs[4]["data"]["tool"] == "Grep"               # tool args travel in data (searchable text + payload)
    # both identical Grep calls survived dedupe — the salt did its job
    grep_events = [e for e in job["events"] if e["type"] == "tool_call"]
    assert len(grep_events) == 2

    r = client.get("/api/v1/jobs", headers=h)
    card = next(j for j in r.json()["jobs"] if j["id"] == jid)
    assert card["source"] == "imported"
    _drain_worker()


def test_transcript_reimport_noop_and_append_adds_new(client, h):
    first = client.post(
        "/api/v1/transcripts",
        json={"format": "claude-code-jsonl", "content": FIXTURE, "source_file": "sid-2.jsonl"},
        headers=h,
    )
    assert first.status_code == 201, first.text
    jid = first.json()["job_id"]

    # unchanged file → pure no-op (salts live in the file itself)
    r = client.post(
        "/api/v1/transcripts",
        json={"format": "claude-code-jsonl", "content": FIXTURE, "source_file": "sid-2.jsonl"},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["imported_events"] == 0
    assert r.json()["skipped_existing"] == 6

    # Claude Code keeps appending to the same file — new records import exactly their entries
    appended = FIXTURE + _line({
        "type": "assistant", "uuid": "a-rec-9", "timestamp": "2026-04-03T20:10:00.000Z",
        "message": {"role": "assistant", "content": [{"type": "text", "text": "Done — logging removed."}]},
    }) + "\n"
    r = client.post(
        "/api/v1/transcripts",
        json={"format": "claude-code-jsonl", "content": appended, "source_file": "sid-2.jsonl"},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["imported_events"] == 1, r.text
    assert r.json()["skipped_existing"] == 6

    r = client.get(f"/api/v1/jobs/{jid}", headers=h)
    evs = r.json()["events"]
    assert len(evs) == 8                                   # intake + 6 original + 1 new
    assert evs[-1]["type"] == "message" and evs[-1]["data"]["role"] == "assistant"
    assert all(e["text"] for e in evs[1:7])                # the six originals, untouched (append-only)
    _drain_worker()


def test_transcript_validation(client, h):
    # unknown format → pydantic boundary names the valid set
    r = client.post("/api/v1/transcripts", json={"format": "carrier-pigeon", "content": FIXTURE}, headers=h)
    assert r.status_code == 422

    # MD text through the transcript endpoint → actionable 400 (not a silent empty job)
    md = "---\nclient: aider\n---\n\n## [progress]\ndid stuff.\n"
    r = client.post(
        "/api/v1/transcripts", json={"format": "claude-code-jsonl", "content": md, "source_file": "x.md"}, headers=h
    )
    assert r.status_code == 400 and "no importable messages" in r.json()["detail"]


# ------------------------------------------------------------------ lm-studio-chat

# Modeled on real LM Studio conversation JSON (0.3.x): versions[]/currentlySelected,
# singleStep + multiStep, genInfo on steps, debugInfoBlock noise, a rejected
# regeneration version, a reasoning-only turn, and a non-conversation role.
LM_FIXTURE = {
    "name": "Debug flaky WebSocket reconnect",
    "pinned": False,
    "createdAt": 1757985544937,
    "preset": "@local:no-think",
    "tokenCount": 512,
    "systemPrompt": "",
    "messages": [
        {
            "versions": [{
                "type": "singleStep",
                "role": "user",
                "content": [{"type": "text", "text": "Why is my WebSocket dropping every minute?"}],
                "preprocessed": {"role": "user", "content": []},   # app-internal — ignored
                "edited": True,
            }],
            "currentlySelected": 0,
        },
        {
            "versions": [
                {   # selected reply: multiStep with a thinking span + noise step
                    "type": "multiStep",
                    "role": "assistant",
                    "steps": [
                        {"type": "contentBlock", "stepIdentifier": "1757985639279-0.568",
                         "content": [{"type": "text",
                                      "text": ("<think>Tracing the reconnect path in my head first.</think>\n\n"
                                               "Let me check the ping interval.\n\n"
                                               "The socket likely drops on idle — I'll inspect the client reconnect loop.")}],
                         "genInfo": {"indexedModelIdentifier": "Acme/Ws-8B-Instruct", "identifier": "ws-8b-instruct"}},
                        {"type": "debugInfoBlock", "stepIdentifier": "x",
                         "debugInfo": "Conversation naming technique: 'prompt'"},   # noise — ignored
                    ],
                },
                {   # rejected regeneration (currentlySelected=0) — must not be imported
                    "type": "singleStep",
                    "role": "assistant",
                    "content": [{"type": "text", "text": "REJECTED VERSION TEXT"}],
                },
            ],
            "currentlySelected": 0,
        },
        {   # reasoning-only turn — imports nothing
            "versions": [{"type": "singleStep", "role": "assistant",
                          "reasoning_content": "internal chain of thought only"}],
            "currentlySelected": 0,
        },
        {   # non-conversation role — skipped in v1
            "versions": [{"type": "singleStep", "role": "tool",
                          "content": [{"type": "text", "text": "TOOL OUTPUT SHOULD NOT IMPORT"}]}],
            "currentlySelected": 0,
        },
    ],
    "lastUsedModel": {"identifier": "ws-8b-instruct", "indexedModelIdentifier": "Acme/Ws-8B-Instruct"},
}
LM_FIXTURE_TEXT = _json.dumps(LM_FIXTURE)


def test_lm_studio_parser_mapping():
    log = parse_transcript("lm-studio-chat", LM_FIXTURE_TEXT)
    fm = log.frontmatter
    assert fm["client"] == "lm-studio" and fm["provider"] == "custom"
    assert fm["model"] == "Acme/Ws-8B-Instruct"          # lastUsedModel wins over step genInfo
    assert fm["task"] == "Debug flaky WebSocket reconnect"  # conversation name

    evs = log.entries
    assert [(e.event_type, e.role) for e in evs] == [
        ("message", "user"),
        ("message", "assistant"),   # reasoning-only + tool-role turns import nothing
    ]
    assert evs[0].text == "Why is my WebSocket dropping every minute?"
    # multiStep: contentBlock text kept, thinking span stripped, noise step ignored,
    # rejected regeneration (versions[1]) not imported
    assert evs[1].text == ("Let me check the ping interval.\n\nThe socket likely drops on idle — "
                           "I'll inspect the client reconnect loop.")
    assert "REJECTED VERSION TEXT" not in _json.dumps([e.text for e in evs])
    assert evs[0].salt == "msg-0" and evs[1].salt == "msg-1"


def test_lm_studio_parser_edge_cases():
    # no lastUsedModel → first step genInfo carries the model; no name → first user prompt is the task
    conv = {
        "messages": [
            {"versions": [{"type": "singleStep", "role": "user",
                           "content": [{"type": "text", "text": "First real prompt."}]}],
             "currentlySelected": 0},
            {"versions": [{"type": "multiStep", "role": "assistant",
                           "steps": [{"type": "contentBlock",
                                      "content": [{"type": "text", "text": "Answer."}],
                                      "genInfo": {"identifier": "local-7b"}}]}],
             "currentlySelected": 0},
        ]
    }
    log = parse_transcript("lm-studio-chat", _json.dumps(conv))
    assert log.frontmatter["model"] == "local-7b"
    assert log.frontmatter["task"] == "First real prompt."

    # invalid currentlySelected → falls back to the first version (known-good converter behavior)
    conv2 = {"name": "t", "messages": [
        {"versions": [{"type": "singleStep", "role": "user", "content": [{"type": "text", "text": "A"}]},
                      {"type": "singleStep", "role": "user", "content": [{"type": "text", "text": "B"}]}],
         "currentlySelected": 9}
    ]}
    log2 = parse_transcript("lm-studio-chat", _json.dumps(conv2))
    assert [e.text for e in log2.entries] == ["A"]

    # bad inputs → actionable errors, never a silent empty job
    for bad, needle in [
        (FIXTURE, "not a single JSON"),                      # Claude Code JSONL is not one object
        (_json.dumps([1, 2]), "one JSON conversation object"),
        (_json.dumps({"name": "x"}), "no 'messages' array"),
        (_json.dumps({"name": "x", "messages": []}), "no importable messages"),
    ]:
        try:
            parse_transcript("lm-studio-chat", bad)
            raise AssertionError(f"expected WorklogError for {needle!r}")
        except WorklogError as e:
            assert needle in str(e), (needle, str(e))


def test_lm_studio_roundtrip_flagged_imported(client, h):
    r = client.post(
        "/api/v1/transcripts",
        json={"format": "lm-studio-chat", "content": LM_FIXTURE_TEXT,
              "source_file": "conversations/1757985544936.conversation.json"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["created_job"] is True and body["entries_in_file"] == 2 and body["imported_events"] == 2
    # no id in the document → identity = short hash of the reported file name (house rule)
    expected_sid = hashlib.sha256(b"conversations/1757985544936.conversation.json").hexdigest()[:16]
    assert body["session_id"] == expected_sid

    jid = body["job_id"]
    job = client.get(f"/api/v1/jobs/{jid}", headers=h).json()
    assert job["source"] == "imported"
    assert job["task"] == "Debug flaky WebSocket reconnect"
    assert job["agent"]["name"] == "lm-studio" and job["agent"]["model"] == "Acme/Ws-8B-Instruct"

    evs = job["events"]
    types = [evs[i]["type"] for i in range(1, 3)]           # seq 0 is the intake system event
    assert types == ["message", "message"]
    assert evs[1]["data"]["role"] == "user" and evs[2]["data"]["role"] == "assistant"
    assert "REJECTED VERSION TEXT" not in _json.dumps(job)

    card = next(j for j in client.get("/api/v1/jobs", headers=h).json()["jobs"] if j["id"] == jid)
    assert card["source"] == "imported"
    _drain_worker()


def test_lm_studio_reimport_noop_and_append_adds_new(client, h):
    src = "conversations/999.conversation.json"
    first = client.post(
        "/api/v1/transcripts", json={"format": "lm-studio-chat", "content": LM_FIXTURE_TEXT, "source_file": src},
        headers=h,
    )
    assert first.status_code == 201, first.text
    jid = first.json()["job_id"]

    # unchanged chat → pure no-op (salts are positional: msg-<i>)
    r = client.post(
        "/api/v1/transcripts", json={"format": "lm-studio-chat", "content": LM_FIXTURE_TEXT, "source_file": src},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["imported_events"] == 0
    assert r.json()["skipped_existing"] == 2

    # chat keeps growing — the new turn appends exactly one entry (position msg-4…)
    conv = _json.loads(LM_FIXTURE_TEXT)
    conv["messages"].append({
        "versions": [{"type": "singleStep", "role": "assistant",
                      "content": [{"type": "text", "text": "Done — backoff added, drops gone."}]}],
        "currentlySelected": 0,
    })
    r = client.post(
        "/api/v1/transcripts", json={"format": "lm-studio-chat", "content": _json.dumps(conv), "source_file": src},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["imported_events"] == 1, r.text
    assert r.json()["skipped_existing"] == 2

    evs = client.get(f"/api/v1/jobs/{jid}", headers=h).json()["events"]
    assert len(evs) == 4                                   # intake + 2 original + 1 new
    assert evs[-1]["type"] == "message" and evs[-1]["data"]["role"] == "assistant"
    _drain_worker()


# ------------------------------------------------------------------ chatgpt-export

# Modeled on real ChatGPT data exports (2026 shape): mapping node tree, current_node
# branch, a rejected regeneration sibling, an injected hidden node ON the chain,
# system root, mixed part types. `children` are present here but must not matter —
# newer exports drop them and parsers walk parent links only.
CHATGPT_CONV = {
    "id": "c-uuid-0001",
    "conversation_id": "c-uuid-0001",
    "title": "Sort dicts by value",
    "create_time": 1760000000.0,
    "update_time": 1760000300.0,
    "default_model_slug": "gpt-5-mini",
    "is_archived": False,
    "current_node": "a-final",
    "mapping": {
        "sys": {"id": "sys", "parent": None, "children": ["u1"],
                "message": {"author": {"role": "system"}, "create_time": 1760000050.0,
                            "content": {"content_type": "text",
                                        "parts": ["You are a helpful assistant."]},
                            "metadata": {}}},
        "u1": {"id": "u1", "parent": "sys", "children": ["a-old", "a2"],
               "message": {"author": {"role": "user"}, "create_time": 1760000100.0,
                           "content": {"content_type": "text",
                                       "parts": ["How do I sort a list of dicts by value?"]},
                           "metadata": {}}},
        # rejected regeneration — sibling branch off u1, current_node is NOT here
        "a-old": {"id": "a-old", "parent": "u1", "children": [],
                  "message": {"author": {"role": "assistant"}, "create_time": 1760000150.0,
                              "content": {"content_type": "text",
                                          "parts": ["REJECTED DRAFT — should not import"]},
                              "metadata": {}}},
        "a2": {"id": "a2", "parent": "u1", "children": ["u2"],
               "message": {"author": {"role": "assistant"}, "create_time": 1760000200.0,
                           "content": {"content_type": "text",
                                       "parts": ["Use sorted(items, key=lambda kv: kv[1])."]},
                           "metadata": {}}},
        "u2": {"id": "u2", "parent": "a2", "children": ["a-hidden"],
               "message": {"author": {"role": "user"}, "create_time": 1760000250.0,
                           "content": {"content_type": "text",
                                       "parts": ["Does it stay stable?"]},
                           "metadata": {}}},
        # injected model-internal note — on the chain but hidden → dropped
        "a-hidden": {"id": "a-hidden", "parent": "u2", "children": ["a-final"],
                     "message": {"author": {"role": "assistant"}, "create_time": 1760000270.0,
                                 "content": {"content_type": "text",
                                             "parts": ["INJECTED NOTE — hidden from conversation"]},
                                 "metadata": {"is_visually_hidden_from_conversation": True}}},
        "a-final": {"id": "a-final", "parent": "a-hidden", "children": [],
                    "message": {"author": {"role": "assistant"}, "create_time": 1760000300.0,
                                "content": {"content_type": "text",
                                            "parts": ["Yes — Python's sort is stable.",
                                                       {"type": "image_url", "url": "https://example.com/chart.png"}]},
                                "metadata": {}}},
    },
}
CHATGPT_TEXT = _json.dumps(CHATGPT_CONV)


def test_chatgpt_parser_mapping():
    log = parse_transcript("chatgpt-export", CHATGPT_TEXT)
    fm = log.frontmatter
    assert fm["client"] == "chatgpt" and fm["provider"] == "openai"
    assert fm["model"] == "gpt-5-mini"                    # default_model_slug
    assert fm["task"] == "Sort dicts by value"            # conversation title
    assert fm["session_id"] == "c-uuid-0001"              # in-document identity

    evs = log.entries
    assert [(e.event_type, e.role) for e in evs] == [
        ("message", "user"),          # system root skipped by role
        ("message", "assistant"),
        ("message", "user"),
        ("message", "assistant"),     # hidden node dropped, image part skipped
    ]
    assert evs[0].text == "How do I sort a list of dicts by value?"
    assert evs[3].text == "Yes — Python's sort is stable."   # non-text part not leaked in
    dumped = _json.dumps([e.text for e in evs])
    assert "REJECTED DRAFT" not in dumped                 # sibling branch stays out
    assert "INJECTED NOTE" not in dumped                  # hidden node dropped
    assert "example.com/chart.png" not in dumped          # image part skipped (v1)
    # node ids are the salts — stable natural identity, order = branch order root→leaf
    assert [e.salt for e in evs] == ["u1", "a2", "u2", "a-final"]
    # advisory timestamps carried from message create_time (epoch s → UTC)
    assert evs[0].ts == datetime.fromtimestamp(1760000100.0, tz=timezone.utc)


def test_chatgpt_parser_edge_cases():
    # crafted cycle must terminate (visited-set guard), keeping the reachable nodes
    cyc = {"mapping": {
        "a": {"id": "a", "parent": "b",
              "message": {"author": {"role": "user"}, "content": {"parts": ["one"]}}},
        "b": {"id": "b", "parent": "a",
              "message": {"author": {"role": "assistant"}, "content": {"parts": ["two"]}}}
    }, "current_node": "a"}
    log = parse_transcript("chatgpt-export", _json.dumps(cyc))   # must terminate
    got = sorted((e.role, e.text) for e in log.entries)
    assert got == [("assistant", "two"), ("user", "one")]        # both reachable nodes kept; no order promised on a cycle

    # no usable current_node → every node, deterministic order by create_time
    fb = {"mapping": {
        "z1": {"id": "z1", "parent": None,
               "message": {"author": {"role": "assistant"}, "create_time": 20.0,
                           "content": {"parts": ["later"]}}},
        "z0": {"id": "z0", "parent": None,
               "message": {"author": {"role": "user"}, "create_time": 10.0,
                           "content": {"parts": ["first"]}}}
    }}
    log2 = parse_transcript("chatgpt-export", _json.dumps(fb))
    assert [(e.role, e.text) for e in log2.entries] == [("user", "first"), ("assistant", "later")]

    # bad inputs → actionable errors naming the right next step
    for bad, needle in [
        (_json.dumps([CHATGPT_CONV]), "ONE conversation object"),   # conversations.json array
        (_json.dumps({"name": "x"}), "no 'mapping' nodes"),
        (FIXTURE, "not valid JSON"),                                 # Claude Code JSONL
    ]:
        try:
            parse_transcript("chatgpt-export", bad)
            raise AssertionError(f"expected WorklogError for {needle!r}")
        except WorklogError as e:
            assert needle in str(e), (needle, str(e))


def test_chatgpt_roundtrip_flagged_imported(client, h):
    r = client.post(
        "/api/v1/transcripts",
        json={"format": "chatgpt-export", "content": CHATGPT_TEXT,
              "source_file": "export.zip::c-uuid-0001"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["created_job"] is True and body["session_id"] == "c-uuid-0001"
    assert body["entries_in_file"] == 4 and body["imported_events"] == 4

    jid = body["job_id"]
    job = client.get(f"/api/v1/jobs/{jid}", headers=h).json()
    assert job["source"] == "imported"
    assert job["task"] == "Sort dicts by value"
    assert job["agent"]["name"] == "chatgpt" and job["agent"]["model"] == "gpt-5-mini"

    evs = job["events"]
    types = [evs[i]["type"] for i in range(1, 5)]           # seq 0 is the intake system event
    assert types == ["message", "message", "message", "message"]
    roles = [evs[i]["data"]["role"] for i in range(1, 5)]
    assert roles == ["user", "assistant", "user", "assistant"]
    # advisory client-claimed time is carried (P2/P3 semantics)
    expected_ts = datetime.fromtimestamp(1760000100.0, tz=timezone.utc).isoformat(timespec="seconds")
    assert evs[1]["data"].get("worklog_ts") == expected_ts

    card = next(j for j in client.get("/api/v1/jobs", headers=h).json()["jobs"] if j["id"] == jid)
    assert card["source"] == "imported"
    _drain_worker()


def test_chatgpt_later_export_appends_new_turns(client, h):
    src = "export2.zip::c-uuid-0001"
    first = client.post(
        "/api/v1/transcripts", json={"format": "chatgpt-export", "content": CHATGPT_TEXT,
                                     "source_file": src},
        headers=h,
    )
    assert first.status_code == 201, first.text
    jid = first.json()["job_id"]

    # a LATER export of the same chat: new turns appended to the branch (new node ids),
    # old nodes byte-identical → exactly two new entries import
    later = _json.loads(CHATGPT_TEXT)
    later["current_node"] = "a4"
    later["mapping"]["u3"] = {"id": "u3", "parent": "a-final", "children": ["a4"],
                              "message": {"author": {"role": "user"}, "create_time": 1760099900.0,
                                          "content": {"parts": ["Now sort by key descending?"]},
                                          "metadata": {}}}
    later["mapping"]["a4"] = {"id": "a4", "parent": "u3", "children": [],
                              "message": {"author": {"role": "assistant"}, "create_time": 1760099950.0,
                                          "content": {"parts": ["sorted(items, key=lambda kv: -kv[1])"]},
                                          "metadata": {}}}
    r = client.post(
        "/api/v1/transcripts", json={"format": "chatgpt-export", "content": _json.dumps(later),
                                     "source_file": src},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["imported_events"] == 2, r.text
    assert r.json()["skipped_existing"] == 4               # node-id salts matched the originals

    evs = client.get(f"/api/v1/jobs/{jid}", headers=h).json()["events"]
    assert len(evs) == 7                                   # intake + 4 original + 2 new
    assert [e["data"]["role"] for e in evs[5:]] == ["user", "assistant"]
    _drain_worker()
