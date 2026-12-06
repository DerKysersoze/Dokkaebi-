"use client";

/**
 * Composer — the harness input (mockup `docs/mockups/harness`, `.composer`):
 * the board ask-box idiom — a textarea + attached light send button, a "thinking…"
 * busy state, and the honest footnote: read-only tools in the PoC (the harness
 * can look, not act) + where the record lands (the chat's job, surface="chat").
 *
 * While a turn is in flight the button becomes a stop (abort) — a hung local
 * model must never trap the composer.
 */
import { useEffect, useRef, useState } from "react";
import { Icon } from "../chrome/icons";

/** Project-scoped suggestions — what you might want to do with the attached
 *  project. Clicking fills the composer (the user can edit before sending). */
function projectSuggestions(project: string): { label: string; text: string }[] {
  return [
    { label: "summarize the work", text: `Summarize all the work done on the ${project} project — every card in one line, plus the overall picture.` },
    { label: "what's active", text: `What work on ${project} is active, paused, or waiting right now?` },
    { label: "what's delivered", text: `What has been delivered on ${project}? List the completed work with its outcome.` },
    { label: "recent activity", text: `What happened on ${project} recently? Summarize the latest events.` },
    { label: "goal & state", text: `What is the ${project} project's goal, and what does its board look like right now?` },
  ];
}

export function Composer({
  onSend,
  busy,
  onStop,
  disabled,
  project,
  onDetachProject,
}: {
  onSend: (text: string) => void;
  busy: boolean;
  onStop: () => void;
  disabled?: boolean;
  project: string | null;
  onDetachProject: () => void;
}) {
  const [v, setV] = useState("");
  const ta = useRef<HTMLTextAreaElement>(null);

  // auto-grow (the mockup caps at 110px)
  useEffect(() => {
    const el = ta.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 110) + "px";
  }, [v]);

  function send() {
    const text = v.trim();
    if (!text || busy) return;
    setV("");
    onSend(text);
  }

  function fill(text: string) {
    setV(text);
    ta.current?.focus();
  }

  const suggestions = project ? projectSuggestions(project) : [];

  return (
    <div className="border-t border-zinc-800/70 bg-zinc-950/60 px-5 pb-3 pt-2.5">
      {/* attached project — the chip says it's on the chat; the suggestions are
          what you might want to do with it (click fills the composer) */}
      {project && (
        <div className="mb-2 flex flex-wrap items-center gap-1.5">
          <span
            className="inline-flex items-center gap-1 rounded-md border border-sky-400/40 bg-sky-400/10 px-2 py-0.5 text-[11px] font-medium text-sky-300"
            title="attached to this chat — the model is told to use harness_project for it"
          >
            <Icon name="folder" size={11} className="shrink-0" />
            <span className="max-w-[26ch] truncate">{project}</span>
            <button
              onClick={onDetachProject}
              title="detach the project from this chat"
              aria-label="Detach project"
              className="ml-0.5 text-sky-400/70 transition-colors hover:text-sky-200"
            >
              <Icon name="x" size={11} />
            </button>
          </span>
          <span className="text-[10px] uppercase tracking-wider text-zinc-600">ask about it:</span>
          {suggestions.map((s) => (
            <button
              key={s.label}
              onClick={() => fill(s.text)}
              className="rounded-full border border-zinc-700 px-2.5 py-0.5 text-[11px] text-zinc-400 transition-colors hover:border-zinc-500 hover:text-zinc-200"
            >
              {s.label}
            </button>
          ))}
        </div>
      )}
      <div className="flex items-stretch">
        <textarea
          ref={ta}
          rows={1}
          value={v}
          onChange={(e) => setV(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send();
            }
          }}
          placeholder={
            disabled
              ? "no model provisioned — see the setup note"
              : project
                ? `ask about ${project}…  or pick a suggestion above`
                : "ask your work log…  e.g. 'what did the agents do this week?'"
          }
          className="max-h-[110px] flex-1 resize-none rounded-l-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-xs leading-relaxed text-zinc-300 outline-none placeholder:text-zinc-600 focus:border-zinc-500"
        />
        {busy ? (
          <button
            onClick={onStop}
            className="flex items-center gap-1.5 rounded-r-lg border border-l-0 border-rose-500/50 bg-rose-500/10 px-3.5 text-xs font-medium text-rose-300 transition-colors hover:bg-rose-500/20"
            title="stop this turn"
          >
            <span className="h-2 w-2 rounded-sm bg-rose-400" /> stop
          </button>
        ) : (
          <button
            onClick={send}
            disabled={!v.trim() || disabled}
            className="flex items-center gap-1.5 rounded-r-lg border border-l-0 border-zinc-700 bg-zinc-100 px-3.5 text-xs font-medium text-zinc-950 transition-colors hover:bg-white disabled:cursor-default disabled:opacity-50"
          >
            <Icon name="send" size={13} /> send
          </button>
        )}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px] text-zinc-600">
        <span
          className="inline-flex items-center gap-1.5 rounded-full border border-zinc-800 px-2.5 py-0.5 text-zinc-500"
          title="write tools are post-PoC, behind a confirm UX (plan §8 decision 4)"
        >
          <Icon name="lock" size={11} /> read-only tools in the PoC — the harness can look, not act
        </span>
        <span>
          turns · tool calls · exact tokens land on the chat&rsquo;s job{" "}
          <span className="font-mono text-zinc-600">surface=&quot;chat&quot;</span>
        </span>
      </div>
    </div>
  );
}
