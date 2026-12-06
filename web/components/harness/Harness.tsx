"use client";

/**
 * Harness — the /harness orchestrator (Phase 3, docs/ai-harness-plan.md).
 * Owns all surface state and composes the five pieces:
 *   bar (SurfaceBar + ModelPicker)
 *   ChatsRail (left — projects group · active · collapsible archived · collapsible trash)
 *   Thread (record + live block, citations, usage footers)
 *   Composer (input · send/stop)
 *
 * Data flow — record is truth:
 *   send() → POST /api/v1/harness/chat (SSE) → the live block streams in
 *          → on a clean finish: refetch GET /chats (rail) + GET /chats/{id}
 *            (canonical record) and swap the live block for the record.
 * A user action mid-stream (open another chat · new chat · stop) aborts the
 * stream — the mirrored user turn is on the record either way.
 *
 * Honest states: no provisioned models → a setup card naming the exact env
 * keys; a stream-level `error` event → the live block keeps the amber note
 * (the record is NOT swapped in over it — that would duplicate the user turn).
 */
import { useEffect, useRef, useState } from "react";
import {
  api,
  setToken,
  harnessStreamChat,
  type HarnessChat,
  type HarnessChatDetail,
  type HarnessModelsView,
  type ProjectListItem,
} from "../../lib/api";
import { useShell } from "../AppShell";
import { SurfaceBar } from "../chrome/SurfaceBar";
import { Icon } from "../chrome/icons";
import { ChatsRail } from "./ChatsRail";
import { Composer } from "./Composer";
import { ModelPicker } from "./ModelPicker";
import { Thread, type LiveState } from "./Thread";

/** New-chat hero suggestions (locked mockup — the question + the loop it runs). */
const SUGGESTIONS = [
  { q: "What did the agents do on this project this week?", k: "harness_jobs · harness_search → cited answer" },
  { q: "Any open risks?", k: "harness_search · harness_job → risks with seq citations" },
  { q: "Summarize the most recent completed job", k: "harness_job → digest-style answer" },
];

const CODE = "rounded bg-zinc-800/80 px-1 py-px font-mono text-[10.5px] text-zinc-300";

/** Client-side chat key — the same shape the server mints (`c-` + 16 hex). */
function genKey(): string {
  const b = new Uint8Array(8);
  crypto.getRandomValues(b);
  return "c-" + Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}

/** The rail and the `chat` SSE event both carry the key as `chat|<key>` — the
    server's job identity. `POST /chat` wants the RAW key (it re-prefixes
    internally), so strip it before resending. */
const rawKey = (k: string): string => (k.startsWith("chat|") ? k.slice(5) : k);

export function Harness() {
  const { jobs } = useShell();
  const [models, setModels] = useState<HarnessModelsView | null>(null);
  const [model, setModel] = useState("auto");
  const [projects, setProjects] = useState<ProjectListItem[]>([]);
  const [project, setProject] = useState<string | null>(null); // the project attached to the ACTIVE chat
  const [chats, setChats] = useState<HarnessChat[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [active, setActive] = useState<HarnessChatDetail | null>(null);
  const [live, setLive] = useState<LiveState | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);

  // Refs mirror the state the async stream mutates — the onEvent closure must
  // never read stale React state mid-stream.
  const liveRef = useRef<LiveState | null>(null);
  const activeIdRef = useRef<string | null>(null);
  const activeKeyRef = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const setLiveBoth = (v: LiveState | null) => {
    liveRef.current = v;
    setLive(v);
  };

  /* ------------------------------------------------ initial load (one read each) */
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [mv, cs, ps] = await Promise.all([
          api.harnessModels(),
          api.harnessChats(),
          api.listProjects().catch(() => ({ projects: [] as ProjectListItem[] })),
        ]);
        if (!alive) return;
        setModels(mv);
        setChats(cs.chats);
        setProjects(ps.projects || []);
        // reopen the newest non-trashed chat (trashed ones stay in the trash group)
        const first = cs.chats.find((c) => !c.trashed);
        // per-chat model pick (plan §3.5): the reopened chat's last pick wins, else the saved pref, else auto
        setModel(first?.model || mv.pref_resolved || mv.pref || "auto");
        setProject(first?.project || null); // the attachment follows the chat it belongs to
        if (first) {
          activeIdRef.current = first.id;
          activeKeyRef.current = rawKey(first.key);
          setActiveId(first.id);
          api
            .harnessChat(first.id)
            .then((d) => {
              if (alive && activeIdRef.current === first.id) setActive(d);
            })
            .catch((e: any) => {
              if (e?.auth) return setToken(null);
              if (alive) setErr(e?.message || String(e));
            });
        }
      } catch (e: any) {
        if (!alive) return;
        if (e?.auth) return setToken(null);
        setErr(e?.message || String(e));
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  /* ------------------------------------------------ rail actions */

  function stopStream() {
    abortRef.current?.abort();
    abortRef.current = null;
    setBusy(false);
  }

  function openChat(id: string) {
    if (busy) stopStream(); // a user action wins — the mirrored turn is on the record
    const c = chats.find((x) => x.id === id);
    if (!c) return;
    activeIdRef.current = id;
    activeKeyRef.current = rawKey(c.key);
    setLiveBoth(null);
    setActiveId(id);
    setActive(null);
    setErr("");
    setModel(c.model || "auto"); // the picker follows the chat it belongs to
    setProject(c.project || null); // the attached project follows the chat it belongs to
    api
      .harnessChat(id)
      .then((d) => {
        if (activeIdRef.current === id) setActive(d);
      })
      .catch((e: any) => {
        if (e?.auth) return setToken(null);
        if (activeIdRef.current === id) setErr(e?.message || String(e));
      });
  }

  function newChat() {
    if (busy) stopStream();
    activeIdRef.current = null;
    activeKeyRef.current = null;
    setLiveBoth(null);
    setActiveId(null);
    setActive(null);
    setErr("");
    setModel("auto"); // a fresh chat starts on the chain
    setProject(null); // …and unattached
  }

  function toggleProject(name: string) {
    setProject((cur) => (cur === name ? null : name));
  }

  async function onAction(id: string, action: "archive" | "restore" | "trash") {
    setErr("");
    try {
      await api.harnessChatAction(id, action);
      const r = await api.harnessChats(); // the rail is the single source of truth
      setChats(r.chats);
    } catch (e: any) {
      if (e?.auth) return setToken(null);
      setErr(e?.message || String(e));
    }
  }

  /* ------------------------------------------------ the streamed turn */

  function handleEvent(ev: any, myKey: string) {
    // If the user navigated away since this stream started, don't paint it
    // into another chat — the stream is abandoned, its record stays on the job.
    if (activeKeyRef.current !== myKey || !liveRef.current) return;
    const L = liveRef.current;
    switch (ev.type) {
      case "chat": // first — the resolved identity (new chats get their id here)
        activeIdRef.current = ev.id;
        activeKeyRef.current = rawKey(ev.key);
        setActiveId(ev.id);
        break;
      case "model": // the provision that answers ("none" = the evidence-only fallback)
        L.model = typeof ev.entry === "string" ? ev.entry : null;
        break;
      case "delta":
        L.text += typeof ev.text === "string" ? ev.text : "";
        break;
      case "tool": // a read-only tool call started → the pending chip
        L.tools.push({
          id: ev.id != null ? String(ev.id) : String(L.tools.length),
          name: String(ev.name ?? "tool"),
          args: typeof ev.arguments === "string" ? ev.arguments : ev.arguments ? JSON.stringify(ev.arguments) : "",
          status: "pending",
        });
        break;
      case "tool_done": // resolves the chip (by id, or the newest pending of the same name)
        {
          const t =
            L.tools.find((x) => x.id === String(ev.id ?? "")) ||
            [...L.tools].reverse().find((x) => x.name === ev.name && x.status === "pending") ||
            null;
          if (t) {
            t.status = ev.ok === false ? "err" : "ok";
            t.preview = typeof ev.preview === "string" ? ev.preview : ev.ok === false ? "failed" : "ok";
          }
        }
        break;
      case "usage": // exact tokens for the round
        L.usage = {
          prompt: Number(ev.prompt) || 0,
          completion: Number(ev.completion) || 0,
          total: Number(ev.total) || 0,
        };
        break;
      case "warn": // soft notes (tool budget, a mid-round model failure)
        L.warns.push(typeof ev.message === "string" ? ev.message : "note");
        break;
      case "error": // hard stream-level error (the turn is still mirrored on the record)
        L.error = typeof ev.message === "string" ? ev.message : "the model call failed";
        break;
      case "done": // always last — stop | error | tool_budget | offline
        L.finish = typeof ev.finish === "string" ? ev.finish : "done";
        break;
    }
    setLive({ ...L });
  }

  async function send(text: string) {
    if (busy) return;
    const myKey = rawKey(activeKeyRef.current || genKey());
    activeKeyRef.current = myKey;
    const ctl = new AbortController();
    abortRef.current = ctl;
    setLiveBoth({ userText: text, model: null, text: "", tools: [], usage: null, warns: [], error: null, finish: null });
    setBusy(true);
    setErr("");
    let streamErr: any = null;
    try {
      // project: the attachment is sent every turn — "" detaches (clears the pin),
      // the name pins it; the server mirrors both onto the chat's meta
      await harnessStreamChat({ chat_key: myKey, message: text, model, project: project ?? "" }, (ev) => handleEvent(ev, myKey), ctl.signal);
    } catch (e: any) {
      streamErr = e;
    }
    abortRef.current = null;
    setBusy(false);
    const refreshRail = () => api.harnessChats().then((r) => setChats(r.chats)).catch(() => {});

    if (streamErr) {
      if (streamErr.name === "AbortError" || ctl.signal.aborted) return refreshRail(); // user stop — the frozen live block stands
      if (streamErr.auth) return setToken(null);
      setLiveBoth(null); // pre-stream HTTP errors (400/409) never mirrored anything
      if (streamErr.http === 409) setErr("this chat is trashed or closed — restore it in the rail, or start a new chat");
      else setErr(streamErr.message || String(streamErr));
      return refreshRail();
    }

    if (liveRef.current?.error) return refreshRail(); // a stream error — keep the live block + its amber note

    // clean finish — the record is truth: refetch rail + canonical thread,
    // then swap the live block for the record (batched — no flicker).
    try {
      const id = activeIdRef.current;
      const [cs, det] = await Promise.all([api.harnessChats(), id ? api.harnessChat(id) : Promise.resolve(null)]);
      setChats(cs.chats);
      if (det) {
        setActive(det);
        setLiveBoth(null);
      }
    } catch {
      /* keep the live block — the record refetch is a nicety */
    }
  }

  /* ------------------------------------------------ derived */

  const noModels = !!models && models.models.length === 0;

  function modelLabel(id: string | null): string {
    if (!id) return "…";
    if (id === "none") return "no model · evidence-only";
    return models?.models.find((m) => m.id === id)?.label || id;
  }

  const resolveJob = (short: string): string | null => {
    const j = jobs.find((x) => x.id.startsWith(short)); // short ids → the board's full uuid
    return j ? j.id : null; // full uuids pass through in Thread's CitedText
  };

  /* ------------------------------------------------ empty states */

  const setupCard = (
    <div className="rounded-xl border border-dashed border-zinc-800 bg-zinc-900/30 px-4 py-4 text-[12.5px] leading-relaxed text-zinc-500">
      <div className="mb-1.5 flex items-center gap-2 text-[13px] font-semibold text-zinc-200">
        <Icon name="sliders" size={15} className="text-sky-400" /> no models provisioned
      </div>
      The harness needs at least one chat model. In the API&rsquo;s <code className={CODE}>.env</code>, then restart it:
      <ul className="my-2 flex flex-col gap-1.5">
        <li className="flex gap-2">
          <span className="mt-px h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
          <span>
            local — start LM Studio&rsquo;s server with a model loaded, then set <code className={CODE}>DOKKAEBI_LMSTUDIO_URL</code>{" "}
            (e.g. <code className={CODE}>http://localhost:1235/v1</code>) + <code className={CODE}>DOKKAEBI_LMSTUDIO_MODEL</code>
          </span>
        </li>
        <li className="flex gap-2">
          <span className="mt-px h-1.5 w-1.5 shrink-0 rounded-full bg-zinc-500" />
          <span>
            cloud — set <code className={CODE}>OPENAI_API_KEY</code> or <code className={CODE}>ANTHROPIC_API_KEY</code> (chain model ids
            via <code className={CODE}>DOKKAEBI_OPENAI_CHAT_MODEL</code> · <code className={CODE}>DOKKAEBI_ANTHROPIC_CHAT_MODEL</code>)
          </span>
        </li>
      </ul>
      <span className="text-zinc-400">auto</span> then answers from the first reachable provision.
    </div>
  );

  const hero = (
    <div className="flex flex-col gap-4">
      <div className="rounded-xl border border-dashed border-zinc-800 bg-zinc-900/30 px-4 py-4">
        <div className="flex items-center gap-2 text-[13px] font-semibold text-zinc-200">
          <Icon name="search" size={16} className="text-sky-400" /> ask your work log
        </div>
        <p className="mt-1.5 text-[12.5px] leading-relaxed text-zinc-500">
          The harness reads jobs, events and handoffs with <b className="text-zinc-300">read-only tools</b> — every answer is cited,
          and every turn, tool call and token is recorded on the chat&rsquo;s job.
        </p>
      </div>
      <div className="flex flex-col gap-2">
        {SUGGESTIONS.map((s) => (
          <button
            key={s.q}
            onClick={() => send(s.q)}
            disabled={busy || noModels || loading}
            className="rounded-xl border border-zinc-800 bg-zinc-900/50 px-3.5 py-2.5 text-left transition-colors hover:border-zinc-600 hover:bg-zinc-900 disabled:cursor-default disabled:opacity-50"
          >
            <div className="text-[13px] font-medium text-zinc-200">{s.q}</div>
            <div className="mt-0.5 font-mono text-[10.5px] text-zinc-600">{s.k}</div>
          </button>
        ))}
      </div>
    </div>
  );

  /* ------------------------------------------------ the surface */

  const bar = (
    <SurfaceBar
      title={
        <span className="flex items-center gap-2">
          <Icon name="sparkles" size={15} className="text-sky-400" /> Harness
        </span>
      }
      crumb={
        activeId ? (
          <span className="flex min-w-0 items-center gap-1.5 text-xs text-zinc-500">
            <Icon name="chevron" size={12} className="shrink-0 text-zinc-600" />
            <b className="max-w-[36ch] truncate font-semibold text-zinc-300" title={active?.title}>
              {active?.title || "…"}
            </b>
            {active?.archived && (
              <span className="rounded border border-zinc-700 px-1.5 py-px text-[10px] text-zinc-400">archived</span>
            )}
            {active?.trashed && (
              <span className="rounded border border-rose-500/35 bg-rose-500/10 px-1.5 py-px text-[10px] font-medium text-rose-300">
                trashed
              </span>
            )}
          </span>
        ) : (
          <span className="flex items-center gap-1.5 text-xs text-zinc-500">
            <Icon name="chevron" size={12} className="shrink-0 text-zinc-600" />
            <b className="font-semibold text-zinc-400">new chat</b>
          </span>
        )
      }
      right={models && <ModelPicker models={models.models} value={model} onChange={setModel} />}
    />
  );

  return (
    <div className="flex w-full flex-col bg-zinc-950" style={{ height: "calc(100vh - var(--surfacebar-h, 0px))" }}>
      {bar}
      {err && (
        <div className="flex items-center gap-2 border-b border-rose-500/25 bg-rose-500/10 px-4 py-1.5 text-[11.5px] text-rose-200">
          <Icon name="x" size={12} className="shrink-0" />
          <span className="min-w-0 flex-1 truncate" title={err}>
            {err}
          </span>
          <button onClick={() => setErr("")} className="shrink-0 text-rose-300/80 transition-colors hover:text-rose-200">
            dismiss
          </button>
        </div>
      )}
      <div className="flex min-h-0 flex-1">
        <ChatsRail
          chats={chats}
          activeId={activeId}
          busy={busy}
          projects={projects}
          attachedProject={project}
          onOpen={openChat}
          onAction={onAction}
          onNewChat={newChat}
          onToggleProject={toggleProject}
        />
        <div className="flex min-w-0 flex-1 flex-col">
          <Thread
            record={active}
            live={live}
            busy={busy}
            modelLabel={modelLabel}
            resolveJob={resolveJob}
            empty={noModels ? setupCard : hero}
          />
          <Composer onSend={send} busy={busy} onStop={stopStream} disabled={noModels} project={project} onDetachProject={() => setProject(null)} />
        </div>
      </div>
    </div>
  );
}
