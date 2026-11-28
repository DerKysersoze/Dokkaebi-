"""Native transcript importers (docs/session-capture.md — P5).

Each format parser normalizes a vendor-native export into exactly what the MD
work-log path already consumes — a frontmatter dict + `core.worklog.Entry`
tuple — and then flows through the SAME ingestion core (`core.service.
import_transcript` → entry diffing, job identity, provenance stamp, status).
One ingestion implementation; formats are just adapters that produce entries.

Formats (registry):
- "claude-code-jsonl" — Claude Code session transcripts at
  `~/.claude/projects/<project-slug>/<session>.jsonl` (one line = one record).
- "lm-studio-chat" — LM Studio conversation JSON (`<epoch-ms>.conversation.json`
  from the app's Conversations folder; one message object with a versions[]
  array per turn, singleStep or multiStep).
- "chatgpt-export" — ChatGPT "export data" conversations (conversations.json /
  conversations-NNN.json inside the export ZIP; node trees walked up parent
  links from current_node).

Claude Code mapping (v1, built against real 2.x transcripts):
| source                                  | becomes                                        |
|-----------------------------------------|------------------------------------------------|
| user text blocks                        | `[user]` message mirror (IDE-injection wrappers dropped) |
| assistant `text` blocks                 | `[assistant]` message mirrors                  |
| assistant `thinking` blocks             | skipped — internal reasoning, not the work log |
| assistant `tool_use` blocks             | `tool_call` event (`Name: <args digest>`, args in data) |
| user-side `tool_result` blocks          | `note` with a "[result]" prefix — or `error` when flagged is_error (that IS a blocker, and the card should say so) |
| `ai-title` records                      | job task                                       |
| record `sessionId` / `cwd` / `gitBranch`/ `message.model` | frontmatter: session identity / repo (basename of cwd) / branch / model |

Idempotency uses per-occurrence salts (record uuid + block ordinal), so the same
tool called twice in one session imports twice — unlike hand-written MD logs,
where identical lines are treated as accidental repeats. Re-importing an
unchanged file is still a no-op: salts live in the file itself.

Deliberately not imported (v1): `queue-operation` / `file-history-snapshot`
(noise), subagent sidechain folders, token usage (per-request numbers include
context replay — summing them would overstate reality; see limitation #7).
"""

import json
import re
from datetime import datetime, timezone

from .worklog import Entry, ParsedWorklog, WorklogError, _parse_ts

FORMATS = ("claude-code-jsonl", "lm-studio-chat", "chatgpt-export")

# Directory-scan globs per format for the CLI (an explicit single file argument
# is always accepted regardless of name).
DIRECTORY_GLOBS = {
    "claude-code-jsonl": ("*.jsonl",),
    "lm-studio-chat": ("*.conversation.json",),
    "chatgpt-export": ("conversations.json", "conversations-*.json"),
}

ARGS_DISPLAY_LIMIT = 300      # tool_call event text stays readable on the timeline
ARGS_DATA_LIMIT = 2048        # same cap as P1 call-log args digest (house style)
RESULT_TEXT_LIMIT = 800       # results are digests, not blobs — the first lines carry the signal


def parse_transcript(format_: str, text: str) -> ParsedWorklog:
    """Dispatch one transcript to its parser. Unknown formats and empty files
    raise WorklogError (→ 400 at the boundary)."""
    fn = _PARSER.get(format_)
    if fn is None:
        raise WorklogError(f"unknown transcript format '{format_}' — known: {', '.join(FORMATS)}")
    return fn(text)


# ------------------------------------------------------------------ claude code

# ------------------------------------------------------------------ lm studio

def _parse_lm_studio_chat(text: str) -> ParsedWorklog:
    """LM Studio conversation JSON → entries.

    Shape (0.3.x, community-verified; LM Studio warns the structure is not a
    stable contract, so every access below degrades instead of failing):
      { name?, createdAt?, tokenCount?, lastUsedModel?: {indexedModelIdentifier?, identifier?},
        messages: [ { versions: [ { role, type: singleStep|multiStep,
                                     content?: [{type:"text", text}],  # singleStep
                                     steps?:   [ {type:"contentBlock"|..., content?...} ],  # multiStep
                                     reasoning_content? } ],
                     currentlySelected?: int } ] }

    Mapping:
      user/assistant visible text → `message` mirrors (one entry per message,
      version = currentlySelected, else the first — matches known-good converters)
      `thinking…` blocks and `reasoning_content` → dropped (internal reasoning, same policy as Claude Code)
      non-text content blocks, debugInfoBlock steps, unknown roles → skipped
      lastUsedModel identifier (else the first step's genInfo) → agent model
      name (else the first user message) → job task
    Identity: conversations carry no id inside the document — stable re-import
    identity comes from the reported file name (`<epoch-ms>.conversation.json`),
    exactly like the MD path. Salts are positional (`msg-<i>`): unchanged and
    appended chats re-import cleanly; mid-file edits would re-log later turns,
    which append-only truth tolerates (duplicates, never mutation).
    """
    if text is None or not text.strip():
        raise WorklogError("empty transcript — nothing to import")
    try:
        conv = json.loads(text)
    except ValueError as e:
        raise WorklogError(f"not a single JSON conversation object ({e.__class__.__name__})") from None
    if not isinstance(conv, dict):
        raise WorklogError("expected one JSON conversation object at the top level")

    fm = {
        "client": "lm-studio",
        "provider": "custom",          # local model — the identifier carries the real info
        "model": "",
        "task": "",
        "repo": "",
        "branch": "",
        "session_id": "",              # none in-document → identity = hash of source_file (house rule)
    }

    last_used = conv.get("lastUsedModel")
    if isinstance(last_used, dict):
        fm["model"] = str(last_used.get("indexedModelIdentifier") or last_used.get("identifier") or "").strip()[:128]

    messages = conv.get("messages")
    if not isinstance(messages, list):
        raise WorklogError("no 'messages' array — is this an LM Studio conversation export?")

    entries: list[Entry] = []
    task_fallback = ""
    for idx, msg in enumerate(messages):
        if not isinstance(msg, dict):
            continue
        versions = msg.get("versions")
        if not isinstance(versions, list) or not versions:
            continue
        sel = msg.get("currentlySelected")
        version = versions[sel] if isinstance(sel, int) and 0 <= sel < len(versions) else versions[0]
        if not isinstance(version, dict):
            continue
        role = str(version.get("role") or "").strip().lower()
        if role not in ("user", "assistant"):
            continue                            # v1 mirrors conversations only

        texts: list[str] = []                   # visible text, in order of appearance
        blocks = version.get("content")
        if isinstance(blocks, list):
            texts += _lm_text_blocks(blocks)
        steps = version.get("steps")
        if isinstance(steps, list):             # multiStep replies: concatenate contentBlock steps
            for step in steps:
                if not isinstance(step, dict):
                    continue
                if str(step.get("type") or "").lower() != "contentblock":
                    continue                    # debugInfoBlock etc. — noise
                gen = step.get("genInfo")
                if isinstance(gen, dict) and not fm["model"]:
                    fm["model"] = str(gen.get("indexedModelIdentifier") or gen.get("identifier") or "").strip()[:128]
                texts += _lm_text_blocks(step.get("content"))

        text_ = "\n\n".join(texts).strip()
        if not text_:                           # reasoning-only / non-text turns import nothing
            continue
        if role == "user" and not task_fallback:
            task_fallback = text_[:200]
        entries.append(_entry(idx + 1, None, "message", role, text_, f"msg-{idx}"))

    if not entries:
        raise WorklogError("no importable messages found — is this an LM Studio conversation export?")
    fm["task"] = (str(conv.get("name") or "").strip()[:200]) or task_fallback
    return ParsedWorklog(fm, tuple(entries))


def _lm_text_blocks(blocks) -> list[str]:
    """Visible text of a content[] block list — non-text blocks skipped, literal
    thinking spans removed (version-level `reasoning_content` is not imported at all)."""
    out: list[str] = []
    if not isinstance(blocks, list):
        return out
    for b in blocks:
        t = b.get("text") if isinstance(b, dict) else None
        if not isinstance(t, str):
            continue
        t = _strip_thinking(t)
        if t.strip():
            out.append(t.strip())
    return out


def _strip_thinking(text: str) -> str:
    """Remove `thinking…` reasoning spans (thinking models embed them in the text)."""
    return re.sub(r"<think\b[^>]*>.*?</think>", "", text, flags=re.S)


def _parse_claude_code_jsonl(text: str) -> ParsedWorklog:
    if text is None or not text.strip():
        raise WorklogError("empty transcript — nothing to import")

    fm = {
        "client": "claude-code",
        "provider": "anthropic",
        "model": "",
        "task": "",
        "repo": "",
        "branch": "",
        "session_id": "",
    }
    entries: list[Entry] = []
    tool_names: dict[str, str] = {}   # tool_use id → name (for readable result lines)
    task_fallback = ""               # first real user prompt, when no ai-title exists

    for line_no, raw in enumerate(text.splitlines(), start=1):
        raw = raw.strip()
        if not raw:
            continue
        try:
            rec = json.loads(raw)
        except ValueError:
            continue                # partial writes happen on crashes — skip, don't fail the file
        rtype = rec.get("type")
        if not isinstance(rtype, str):
            rtype = None

        msg = rec.get("message")
        if not isinstance(msg, dict):
            msg = {}

        if rtype == "ai-title" and isinstance(rec.get("aiTitle"), str) and rec["aiTitle"].strip():
            fm["task"] = rec["aiTitle"].strip()[:200]      # last title wins (Claude Code refines it)
            continue
        if rtype not in ("user", "assistant"):
            # queue-operation, snapshots, ... are skipped — but some exports or partial
            # writes drop the top-level type while keeping message.role; recover those
            # instead of silently dropping real conversation records.
            if msg.get("role") in ("user", "assistant"):
                rtype = msg["role"]
            else:
                continue

        content = msg.get("content")
        ts_raw = rec.get("timestamp") or None
        salt_root = rec.get("uuid") or f"line{line_no}"

        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        if not isinstance(content, list):
            continue

        # record-level context (first non-empty wins — stable across the file)
        if rtype == "assistant" and not fm["model"] and isinstance(msg.get("model"), str):
            fm["model"] = msg["model"].strip()[:128]
        for key, field in (("cwd", "repo"), ("gitBranch", "branch"), ("sessionId", "session_id")):
            if not fm[field] and isinstance(rec.get(key), str) and rec[key].strip():
                value = rec[key].strip()
                fm[field] = _basename(value) if key == "cwd" else value[:120]

        for ordinal, block in enumerate(content):
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            salt = f"{salt_root}:{ordinal}"

            if btype == "text":
                text_ = (block.get("text") or "").strip()
                if rtype == "user" and _is_ide_injection(text_):
                    continue                       # IDE state wrappers are noise, not the prompt
                if not text_:
                    continue
                if rtype == "user":
                    if not task_fallback:
                        task_fallback = text_[:200]
                    entries.append(_entry(line_no, ts_raw, "message", "user", text_[:4000], salt))
                else:  # assistant
                    entries.append(_entry(line_no, ts_raw, "message", "assistant", text_, salt))

            elif btype == "tool_use" and rtype == "assistant":
                name = str(block.get("name") or "tool").strip()[:64]
                args = block.get("input")
                tool_names[str(block.get("id") or "")] = name
                digest = _json_digest(args)
                text_ = f"{name}: {digest}" if digest else name
                entries.append(_entry(
                    line_no, ts_raw, "tool_call", None, text_, salt,
                    data={"tool": name, "args": _json_full(args)[:ARGS_DATA_LIMIT]},
                ))

            elif btype == "tool_result" and rtype == "user":
                result_text = _flatten_result(block.get("content"))
                if not result_text:
                    continue
                tool_name = tool_names.get(str(block.get("tool_use_id") or ""), "")
                label = f"{tool_name} result" if tool_name else "tool result"
                prefix, text_ = f"[error] {label}: ", f"[result] {label}: "
                is_error = bool(block.get("is_error")) or bool(rec.get("isError") or rec.get("is_error"))
                entries.append(_entry(
                    line_no, ts_raw, "error" if is_error else "note", None,
                    (prefix if is_error else text_) + result_text[:RESULT_TEXT_LIMIT], salt,
                ))
            # thinking blocks: skipped on purpose (see module docstring)

    if not entries:
        raise WorklogError("no importable messages found — is this a Claude Code session transcript?")
    if not fm["task"]:
        fm["task"] = task_fallback
    return ParsedWorklog(fm, tuple(entries))


# ------------------------------------------------------------------ chatgpt export

def _parse_chatgpt_export(text: str) -> ParsedWorklog:
    """ChatGPT "export data" conversation JSON → entries (one call = one conversation).

    Container (2026 exports): a ZIP holding `conversations.json` or sharded
    `conversations-NNN.json` arrays, sometimes wrapped in part-zips — the CLI
    fans a whole export out to one import per conversation; this parser takes a
    single conversation object:
      { title?, create_time?, current_node?,
        mapping?: { node_id: { id, parent, children?, message? } },
        default_model_slug?, conversation_id? | id? }

    Mapping (v1):
      branch = walk from `current_node` up the `parent` links and reverse — newer
        exports dropped `children`, so every maintained parser reads it this way;
        edits/regenerations live as sibling branches and stay out of the import
      user/assistant visible text → `message` mirrors; node id is the salt (stable,
        natural identity — better than positional)
      `system` / `tool` nodes, `is_visually_hidden_from_conversation`, non-text parts
        (images/code-execution/etc.) → skipped in v1
      message create_time (epoch s) → advisory worklog_ts; conversation_id/id → job
        identity; title (else first user prompt) → task; default_model_slug → model
    Crafted/broken exports are guarded against: cycles, bare entries, missing links.
    """
    if text is None or not text.strip():
        raise WorklogError("empty transcript — nothing to import")
    try:
        data = json.loads(text)
    except ValueError as e:
        raise WorklogError(
            f"not valid JSON ({e.__class__.__name__}) — full exports are handled by the CLI "
            "(point it at the .zip or extracted folder)"
        ) from None
    if isinstance(data, list):
        raise WorklogError(
            "this endpoint takes ONE conversation object — pass a single element of "
            "conversations.json (or run the CLI on the whole export)"
        )
    if not isinstance(data, dict):
        raise WorklogError("expected one ChatGPT conversation object")

    mapping = data.get("mapping")
    if not isinstance(mapping, dict) or not mapping:
        raise WorklogError("no 'mapping' nodes — is this a ChatGPT exported conversation?")

    branch = _chatgpt_branch(mapping, data.get("current_node")) or _chatgpt_fallback_nodes(mapping)

    fm = {
        "client": "chatgpt",
        "provider": "openai",
        "model": str(data.get("default_model_slug") or "").strip()[:128],
        "task": "",
        "repo": "",
        "branch": "",
        "session_id": str(data.get("conversation_id") or data.get("id") or "").strip()[:120],
    }

    entries: list[Entry] = []
    task_fallback = ""
    for node in branch:
        msg = node.get("message") if isinstance(node, dict) else None
        if not isinstance(msg, dict):
            continue                                    # bare {}/link-only nodes happen in real exports
        meta = msg.get("metadata")
        if isinstance(meta, dict) and meta.get("is_visually_hidden_from_conversation"):
            continue                                    # injected model-internal notes
        author = msg.get("author")
        role = str(author.get("role") or "").strip().lower() if isinstance(author, dict) else ""
        if role not in ("user", "assistant"):
            continue                                    # system/tool nodes: out of v1 scope
        text_ = _chatgpt_parts_text(msg.get("content"))
        if not text_:
            continue
        salt_root = str(node.get("id") or f"node-{len(entries)}")
        if role == "user" and not task_fallback:
            task_fallback = text_[:200]
        entries.append(_entry(
            len(entries) + 1, _epoch_to_iso(msg.get("create_time")), "message", role, text_, salt_root,
        ))

    if not entries:
        raise WorklogError("no importable messages found — is this a ChatGPT exported conversation?")
    fm["task"] = (str(data.get("title") or "").strip()[:200]) or task_fallback
    return ParsedWorklog(fm, tuple(entries))


def _chatgpt_branch(mapping: dict, current_node) -> list:
    """Root→leaf chain from `current_node` up the parent links (cycle-safe).
    Edits/regenerations are siblings off this chain — they stay out on purpose."""
    chain: list = []
    seen: set[str] = set()
    node_id = current_node if isinstance(current_node, str) else None
    while node_id and node_id in mapping and node_id not in seen:
        seen.add(node_id)
        node = mapping[node_id]
        if not isinstance(node, dict):
            break
        chain.append(node)
        parent = node.get("parent")
        node_id = parent if isinstance(parent, str) else None
    chain.reverse()
    return chain


def _chatgpt_fallback_nodes(mapping: dict) -> list:
    """No usable current_node → every node in deterministic order (best effort)."""
    def key(node):
        msg = node.get("message") if isinstance(node, dict) else None
        ct = msg.get("create_time") if isinstance(msg, dict) else None
        t = float(ct) if isinstance(ct, (int, float)) and not isinstance(ct, bool) else 0.0
        return (t, str(node.get("id") or "") if isinstance(node, dict) else "")
    nodes = [n for n in mapping.values() if isinstance(n, dict)]
    return sorted(nodes, key=key)


def _chatgpt_parts_text(content) -> str:
    """Visible text of a message content object — string parts and {text} objects;
    images / code-execution / other part types are skipped (v1 scope)."""
    if not isinstance(content, dict):
        return ""
    parts = content.get("parts")
    out: list[str] = []
    for p in parts if isinstance(parts, list) else ():
        t = p if isinstance(p, str) else (p.get("text") if isinstance(p, dict) else None)
        if not isinstance(t, str):
            continue
        t = t.strip()
        if t:
            out.append(t)
    return "\n".join(out).strip()


def _epoch_to_iso(value) -> str | None:
    """ChatGPT timestamps are Unix seconds (floats); advisory only, never fatal."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


_PARSER = {  # defined after the parsers so the module loads top-down without forward refs
    "claude-code-jsonl": _parse_claude_code_jsonl,
    "lm-studio-chat": _parse_lm_studio_chat,
    "chatgpt-export": _parse_chatgpt_export,
}


def _entry(line_no, ts_raw, event_type, role, text_, salt, data=None) -> Entry:
    tag = "user" if role == "user" else "assistant" if role == "assistant" else event_type
    return Entry(
        line=line_no,
        ts_raw=ts_raw if isinstance(ts_raw, str) else None,
        ts=_parse_ts(ts_raw if isinstance(ts_raw, str) else None),
        tag=tag,
        event_type=event_type,
        role=role,
        text=text_,
        salt=salt,
        data=data,
    )


# ------------------------------------------------------------------ helpers

def _is_ide_injection(text: str) -> bool:
    """Whole-block IDE state wrappers (`<ide_opened_file>…</ide_opened_file>`) are
    context injections, not the user's prompt — dropping them keeps mirrors clean."""
    t = text.strip()
    return t.startswith("<ide_opened_file>") and t.endswith("</ide_opened_file>")


def _basename(path: str) -> str:
    """Last segment of a Windows or POSIX path (transcripts may come from either)."""
    p = path.strip().rstrip("/\\")
    parts = [seg for seg in re.split(r"[\\/]+", p) if seg]
    return parts[-1][:255] if parts else ""


def _json_digest(value, limit: int = ARGS_DISPLAY_LIMIT) -> str:
    """Single-line compact JSON of tool args — truncated so the timeline stays readable."""
    try:
        s = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        s = str(value)
    if len(s) > limit:
        s = s[:limit] + f" …[+{len(s) - limit} chars]"
    return s


def _json_full(value, limit: int = ARGS_DATA_LIMIT) -> str:
    try:
        s = json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        s = str(value)
    return s[:limit]


def _flatten_result(content) -> str:
    """tool_result content is a string OR a list of {type:text,text} blocks."""
    if isinstance(content, str):
        return " ".join(content.split())
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, dict) and isinstance(b.get("text"), str):
                t = " ".join(b["text"].split())
                if t:
                    parts.append(t)
            elif isinstance(b, str) and b.strip():
                parts.append(" ".join(b.split()))
        return "\n".join(parts).strip()
    return ""
