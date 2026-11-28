"""Workflow taxonomy + deterministic derivation of the workflow-aware card.

Dokkaebi logs every kind of work — code, debugging, research, writing, data,
ops, review, support, planning — not just code. The event stream already
carries the *shape* of the work; this module derives, with no LLM required:

- `work_type`   — which workflow the job belongs to (declared → inferred)
- `fingerprint` — ordered phase runs (kind + count), the "shape" of the work
- `facts`       — the canonical data facts for that workflow (key → one line)
- `outcome`     — a workflow-native result line for the card
- `progress_label` — count-based progress ("3/5 sources") instead of a fake %

Everything here is a pure function over plain data (event dicts or ORM rows —
both are accepted), so tests need no database. `web/lib/workflows.ts` mirrors
the taxonomy (labels/icons/tones) for rendering; the derivation itself always
runs server-side so the board stays cheap.

Kind vocabulary mirrors `web/lib/phases.ts` (`derivePhases`) so the card
fingerprint and the detail-page stepper read as one system.
"""

from __future__ import annotations

FINGERPRINT_CAP = 24  # phase runs per card; older runs are merged into the tail

# ------------------------------------------------------------------ taxonomy

WORKFLOWS: dict[str, dict] = {
    "code": {
        "label": "Code", "icon": "</>", "tone": "em",
        "facts": ["files", "additions", "deletions"],
        "progress": "percent",
    },
    "debug": {
        "label": "Debug", "icon": "⌗", "tone": "rose",
        "facts": ["symptom", "root_cause", "why_failed", "blocked_paths", "smoke_call", "attempts"],
        "progress": "percent",
    },
    "research": {
        "label": "Research", "icon": "⌕", "tone": "sky",
        "facts": ["question", "sources", "findings", "confidence"],
        "progress": "count", "count_keys": ["sources"],
    },
    "writing": {
        "label": "Writing", "icon": "¶", "tone": "amber",
        "facts": ["words", "draft", "sections"],
        "progress": "count", "count_keys": ["draft"],
    },
    "data": {
        "label": "Data", "icon": "▦", "tone": "violet",
        "facts": ["dataset", "rows", "metrics"],
        "progress": "percent",
    },
    "ops": {
        "label": "Ops", "icon": "⚙", "tone": "amber",
        "facts": ["severity", "mitigation", "runs_ok", "runs_failed"],
        "progress": "count", "count_keys": ["runs_ok", "runs_failed"],
    },
    "review": {
        "label": "Review", "icon": "✓", "tone": "sky",
        "facts": ["items", "verdict", "findings"],
        "progress": "count", "count_keys": ["items"],
    },
    "support": {
        "label": "Support", "icon": "✉", "tone": "zinc",
        "facts": ["tickets", "replies", "resolved"],
        "progress": "count", "count_keys": ["resolved"],
    },
    "planning": {
        "label": "Planning", "icon": "◈", "tone": "zinc",
        "facts": ["subtasks", "decisions", "open_questions"],
        "progress": "count", "count_keys": ["subtasks"],
    },
    "custom": {
        "label": "Custom", "icon": "•", "tone": "zinc",
        "facts": ["label"],
        "progress": "percent",
    },
}
WORKFLOW_KEYS = tuple(WORKFLOWS)

# Kinds that count as "the agent is doing work" (intake/note split, phases.ts).
WORKISH_KINDS = {"work", "blocker", "decision", "handoff", "artifacts"}


def workflow_meta(wtype: str | None) -> dict:
    return WORKFLOWS.get(wtype or "", WORKFLOWS["custom"])


# ------------------------------------------------------------------ fingerprint

def classify_event(type_: str, is_first: bool, has_work_so_far: bool) -> str:
    """Map one event to a fingerprint kind (same rules as `derivePhases`).

    Streaming variant: the "trailing system = result" rule is applied by
    `mark_result` when the job closes, since the stream is open-ended."""
    if type_ == "error":
        return "blocker"
    if type_ == "decision":
        return "decision"
    if type_ == "handoff":
        return "handoff"
    if type_ == "artifact":
        return "artifacts"
    if type_ == "system":
        return "intake" if is_first else "system"
    if type_ == "note":
        return "intake" if not has_work_so_far else "note"
    return "work"  # progress / tool_call


def bump_fingerprint(fp: list[dict] | None, kind: str) -> list[dict]:
    """Append one classified event to the run-length fingerprint (O(1))."""
    out = [dict(e) for e in (fp or [])]
    if out and out[-1]["kind"] == kind:
        out[-1]["n"] += 1
    else:
        out.append({"kind": kind, "n": 1})
    if len(out) > FINGERPRINT_CAP:
        head = out[: FINGERPRINT_CAP - 1]
        tail = out[FINGERPRINT_CAP - 1 :]
        out = head + [{"kind": tail[-1]["kind"], "n": sum(e["n"] for e in tail)}]
    return out


def mark_result(fp: list[dict] | None) -> list[dict]:
    """Job closed: the final run reads as the Result phase (phases.ts rule)."""
    out = [dict(e) for e in (fp or [])]
    if out and out[-1]["kind"] in ("system", "blocker", "note", "work", "artifacts"):
        out[-1]["kind"] = "result"
    return out


def fingerprint_from_events(events) -> list[dict]:
    """Exact offline derivation (backfills + tests): full knowledge of the
    stream, so the trailing system event is a proper `result`."""
    evs = list(events)
    fp: list[dict] = []
    for i, e in enumerate(evs):
        type_ = e["type"] if isinstance(e, dict) else e.type
        kinds = {x["kind"] for x in fp}
        if type_ == "system" and i == len(evs) - 1:
            kind = "result"
        else:
            kind = classify_event(type_, i == 0, bool(kinds & WORKISH_KINDS))
        fp = bump_fingerprint(fp, kind)
    return fp


# ------------------------------------------------------------------ inference

# data-key fingerprints per workflow, checked in order (first hit wins).
INFER_KEYS: dict[str, set[str]] = {
    "review": {"verdict", "items"},
    "debug": {"root_cause", "why_failed", "blocked_paths", "symptom"},
    "research": {"sources", "question", "confidence"},
    "writing": {"words", "draft", "sections"},
    "data": {"dataset", "rows", "metrics"},
    "ops": {"severity", "mitigation", "runs_ok", "runs_failed"},
    "support": {"tickets", "replies", "resolved"},
    "planning": {"subtasks"},
    "code": {"files", "additions", "deletions"},
}
INFER_ORDER = tuple(INFER_KEYS)


def _data_of(e) -> dict | None:
    d = e["data"] if isinstance(e, dict) else getattr(e, "data", None)
    return d if isinstance(d, dict) else None


def data_keys(events) -> set[str]:
    keys: set[str] = set()
    for e in events:
        d = _data_of(e)
        if d:
            keys.update(d.keys())
    return keys


def infer_work_type(declared: str | None, events, has_code_change: bool) -> str:
    """Declared type wins; otherwise the data keys tell the story; a job with
    a code change (diff/review) is code work; else custom."""
    if declared and declared in WORKFLOWS:
        return declared
    keys = data_keys(events)
    for wt in INFER_ORDER:
        if INFER_KEYS[wt] & keys:
            return wt
    if has_code_change:
        return "code"
    return "custom"


# ------------------------------------------------------------------ facts & outcome

FACT_VALUE_MAX = 80
FACT_LIMIT = 4


def extract_facts(events, wtype: str, limit: int = FACT_LIMIT) -> list[dict]:
    """Canonical facts for the workflow, newest value per key wins."""
    meta = workflow_meta(wtype)
    evs = list(events)
    out: list[dict] = []
    for key in meta["facts"]:
        if len(out) >= limit:
            break
        for e in reversed(evs):
            d = _data_of(e)
            if not d:
                continue
            v = d.get(key)
            if v is None or v == "":
                continue
            if isinstance(v, (list, tuple)):
                v = len(v)  # a sources list is reported as its count
            out.append({"key": key, "value": str(v)[:FACT_VALUE_MAX]})
            break
    return out


def facts_to_list(wtype: str, facts) -> list[dict]:
    """Normalize digest `facts` (dict) or API facts (list) to ordered [{key, value}]."""
    if isinstance(facts, list):
        out = []
        for f in facts:
            if isinstance(f, dict) and f.get("key"):
                out.append({"key": str(f["key"]), "value": str(f.get("value", ""))[:FACT_VALUE_MAX]})
        return out[:6]
    if isinstance(facts, dict):
        order = workflow_meta(wtype)["facts"]
        out = [{"key": k, "value": str(facts[k])[:FACT_VALUE_MAX]} for k in order if k in facts]
        for k, v in facts.items():
            if k not in order and len(out) < 6:
                out.append({"key": str(k), "value": str(v)[:FACT_VALUE_MAX]})
        return out
    return []


def _int(v) -> int | None:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def outcome_line(wtype: str, facts: list[dict], status: str) -> str | None:
    """The result, in the work type's own terms (None → caller keeps the headline)."""
    f = {x["key"]: x["value"] for x in (facts or [])}
    v = f.get

    if wtype == "code":
        bits = []
        if v("files"):
            bits.append(f"{f['files']} file" + ("" if f["files"] == "1" else "s"))
        if v("additions") and v("deletions"):
            bits.append(f"+{f['additions']}/−{f['deletions']}")
        return " · ".join(bits) or None

    if wtype == "debug":
        bits = []
        if v("root_cause"):
            bits.append(f"Root cause: {f['root_cause']}")
        elif v("symptom"):
            bits.append(f"Symptom: {f['symptom']}")
        if v("smoke_call"):
            bits.append("fix verified")
        if v("why_failed"):
            bits.append(f"failed path: {f['why_failed']}")
        return " · ".join(bits) or None

    if wtype == "research":
        bits = []
        if v("sources"):
            bits.append(f"{f['sources']} sources")
        if v("findings"):
            bits.append(f"{f['findings']} findings")
        if v("confidence"):
            bits.append(f"confidence: {f['confidence']}")
        if not bits and v("question"):
            bits.append(f["question"])
        return " · ".join(bits) or None

    if wtype == "writing":
        bits = []
        if v("draft"):
            bits.append(f"Draft {f['draft']}")
        if v("words"):
            bits.append(f"{f['words']} words")
        if v("sections"):
            bits.append(f"{f['sections']} sections")
        return " · ".join(bits) or None

    if wtype == "data":
        bits = []
        if v("dataset"):
            bits.append(f["dataset"])
        if v("rows"):
            bits.append(f"{f['rows']} rows")
        if v("metrics"):
            bits.append(f"{f['metrics']} metrics")
        return " · ".join(bits) or None

    if wtype == "ops":
        bits = []
        if v("severity"):
            bits.append(f"severity: {f['severity']}")
        if v("mitigation"):
            bits.append(f["mitigation"])
        ok, fail = _int(v("runs_ok")), _int(v("runs_failed"))
        if ok is not None and fail is not None:
            bits.append(f"{ok}/{ok + fail} runs ok")
        elif ok is not None:
            bits.append(f"{ok} runs ok")
        return " · ".join(bits) or None

    if wtype == "review":
        bits = []
        if v("items"):
            bits.append(f"{f['items']} items")
        if v("verdict"):
            bits.append(f"verdict: {f['verdict']}")
        if v("findings"):
            bits.append(f"{f['findings']} findings")
        return " · ".join(bits) or None

    if wtype == "support":
        bits = []
        if v("tickets"):
            bits.append(f"{f['tickets']} tickets")
        if v("resolved"):
            bits.append(f"{f['resolved']} resolved")
        return " · ".join(bits) or None

    if wtype == "planning":
        bits = []
        if v("subtasks"):
            bits.append(f"{f['subtasks']} subtasks")
        if v("decisions"):
            bits.append(f"{f['decisions']} decisions")
        if v("open_questions"):
            bits.append(f"{f['open_questions']} open")
        return " · ".join(bits) or None

    # custom
    if v("label"):
        return f["label"]
    return None


def progress_label(wtype: str, facts: list[dict]) -> str | None:
    """Count-based progress for the card; None → the plain % bar stands in."""
    meta = workflow_meta(wtype)
    if meta.get("progress") != "count":
        return None
    f = {x["key"]: x["value"] for x in (facts or [])}

    if wtype == "ops":
        ok, fail = _int(f.get("runs_ok")), _int(f.get("runs_failed"))
        if ok is not None and fail is not None:
            return f"{ok}/{ok + fail} runs ok"
        if ok is not None:
            return f"{ok} runs ok"
        return None
    if wtype == "support":
        res, tot = _int(f.get("resolved")), _int(f.get("tickets"))
        if res is not None and tot is not None:
            return f"{res}/{tot} resolved"
        if res is not None:
            return f"{res} resolved"
        return None

    key = (meta.get("count_keys") or [None])[0]
    if not key:
        return None
    n = _int(f.get(key))
    if n is None:
        return None
    if key == "draft":
        return f"draft {n}"
    return f"{n} {key}"


# ------------------------------------------------------------------ card assembly

def work_card(
    declared: str | None,
    events,
    has_code_change: bool,
    digest: dict | None,
    status: str,
    fingerprint: list[dict] | None,
) -> dict:
    """Assemble the workflow-aware fields for a job card (see _job_view).

    `digest` is the latest Summary.details (may carry worker-generated
    work_type/facts/outcome); anything missing is derived deterministically
    from the declared type and the event log."""
    det = digest if isinstance(digest, dict) else {}
    wt = declared
    if not (wt and wt in WORKFLOWS):
        wt = det.get("work_type") if isinstance(det.get("work_type"), str) else None
    if not (wt and wt in WORKFLOWS):
        wt = infer_work_type(declared, events, has_code_change)

    facts = facts_to_list(wt, det.get("facts"))
    if not facts:
        facts = extract_facts(events, wt)

    outcome = det.get("outcome")
    if not (isinstance(outcome, str) and outcome.strip()):
        outcome = outcome_line(wt, facts, status)

    return {
        "work_type": wt,
        "fingerprint": [dict(e) for e in (fingerprint or [])],
        "facts": facts,
        "outcome": outcome,
        "progress_label": progress_label(wt, facts),
    }
