"use client";

/**
 * Chats rail — the left pane of the harness (mockup `docs/mockups/harness`,
 * `.chats`): the active chats, then the COLLAPSIBLE archived group, then the
 * COLLAPSIBLE trash group below it (each item carries the "delete in N d"
 * countdown — trash auto-deletes after 30 days, the worker reaper purges).
 *
 * Per-chat actions (the JobCard move-button idiom, `.cib`):
 *   active    → archive (inbox) + trash
 *   archived  → restore (←) + trash
 *   trashed   → restore (←)
 * All three land on `PATCH /api/v1/harness/chats/{id}` (archive|trash|restore).
 */
import { useState } from "react";
import { HarnessChat, ProjectListItem } from "../../lib/api";
import { Icon } from "../chrome/icons";
import { ago } from "../ui";

const CIB =
  "flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-zinc-500 transition-colors hover:bg-zinc-800 hover:text-zinc-200 focus:outline-none focus:ring-2 focus:ring-sky-400/40";

function ChatItem({
  c,
  on,
  onOpen,
  onAction,
}: {
  c: HarnessChat;
  on: boolean;
  onOpen: (id: string) => void;
  onAction: (id: string, action: "archive" | "restore" | "trash") => void;
}) {
  const cls = c.trashed ? "opacity-60 hover:opacity-100" : c.archived ? "opacity-75 hover:opacity-100" : "";
  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => onOpen(c.id)}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onOpen(c.id)}
      className={`cursor-pointer rounded-xl border p-3 transition-colors ${cls} ${
        on ? "border-sky-400/40 bg-zinc-800/40" : "border-zinc-800 bg-zinc-900/50 hover:bg-zinc-900"
      }`}
    >
      <div className="flex items-start gap-1.5">
        <div className="min-w-0 flex-1 truncate text-[13px] font-semibold leading-snug text-zinc-100" title={c.title}>
          {c.title}
        </div>
        <span className="flex shrink-0 items-center gap-0.5" onClick={(e) => e.stopPropagation()}>
          {!c.trashed && !c.archived && (
            <button
              className={CIB}
              title="Archive chat"
              aria-label="Archive chat"
              onClick={() => onAction(c.id, "archive")}
            >
              <Icon name="inbox" size={14} />
            </button>
          )}
          {!c.trashed && (
            <button
              className={CIB}
              title="Move to trash — auto-deletes after 30 days"
              aria-label="Move to trash"
              onClick={() => onAction(c.id, "trash")}
            >
              <Icon name="trash" size={14} />
            </button>
          )}
          {(c.trashed || c.archived) && (
            <button className={CIB} title="Restore chat" aria-label="Restore chat" onClick={() => onAction(c.id, "restore")}>
              <Icon name="arrowl" size={14} />
            </button>
          )}
        </span>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[10.5px] text-zinc-500">
        <span className="tabular-nums">
          {c.turns ?? 0} turn{(c.turns ?? 0) === 1 ? "" : "s"}
        </span>
        <span>· {ago(c.updated_at)}</span>
        {c.trashed && c.delete_in_days != null && (
          <span className="inline-flex items-center gap-1 rounded border border-rose-500/35 bg-rose-500/10 px-1.5 py-px text-[10px] font-medium text-rose-300">
            <span className="h-1 w-1 rounded-full bg-rose-400" /> delete in {c.delete_in_days} d
          </span>
        )}
        {!c.trashed && c.archived && (
          <span className="inline-flex items-center gap-1 rounded border border-zinc-700 px-1.5 py-px text-[10px] text-zinc-400">
            <span className="h-1 w-1 rounded-full bg-zinc-500" /> archived
          </span>
        )}
      </div>
    </div>
  );
}

function GroupHead({
  label,
  count,
  open,
  onToggle,
  hint,
}: {
  label: string;
  count: number;
  open: boolean;
  onToggle: () => void;
  hint?: string;
}) {
  return (
    <button
      onClick={onToggle}
      aria-expanded={open}
      className="flex w-full items-center gap-1.5 rounded px-1 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-zinc-500 transition-colors hover:text-zinc-300"
    >
      <Icon name="chevron" size={12} className={`transition-transform duration-150 ${open ? "rotate-90" : ""}`} />
      <span>{label}</span>
      {hint && (
        <span className="rounded border border-rose-500/35 bg-rose-500/10 px-1.5 py-px text-[9px] font-bold uppercase tracking-wide text-rose-300/90">
          {hint}
        </span>
      )}
      <span className="ml-auto font-mono text-[10px] normal-case text-zinc-600">{count}</span>
    </button>
  );
}

function ProjectItem({ p, on, onToggle }: { p: ProjectListItem; on: boolean; onToggle: () => void }) {
  return (
    <button
      onClick={onToggle}
      title={p.goal ? `${p.name} — ${p.goal}` : p.name}
      aria-pressed={on}
      className={`flex w-full items-center gap-1.5 rounded-lg border px-2 py-1.5 text-left transition-colors ${
        on ? "border-sky-400/40 bg-sky-400/10" : "border-zinc-800 bg-zinc-900/50 hover:bg-zinc-900"
      }`}
    >
      <Icon name="folder" size={13} className={`shrink-0 ${on ? "text-sky-300" : "text-zinc-500"}`} />
      <span className={`min-w-0 flex-1 truncate text-[12px] font-medium ${on ? "text-sky-200" : "text-zinc-300"}`}>
        {p.name}
      </span>
      <span className="shrink-0 font-mono text-[10px] tabular-nums text-zinc-600" title="jobs in this project">
        {p.job_count ?? 0}
      </span>
      {on && <Icon name="check" size={12} className="shrink-0 text-sky-300" />}
    </button>
  );
}

export function ChatsRail({
  chats,
  activeId,
  busy,
  projects,
  attachedProject,
  onOpen,
  onAction,
  onNewChat,
  onToggleProject,
}: {
  chats: HarnessChat[];
  activeId: string | null;
  busy: boolean;
  projects: ProjectListItem[];
  attachedProject: string | null;
  onOpen: (id: string) => void;
  onAction: (id: string, action: "archive" | "restore" | "trash") => void;
  onNewChat: () => void;
  onToggleProject: (name: string) => void;
}) {
  const [arcOpen, setArcOpen] = useState(false);
  const [trashOpen, setTrashOpen] = useState(false);
  const [projOpen, setProjOpen] = useState(false);

  const active = chats.filter((c) => !c.archived && !c.trashed);
  const archived = chats.filter((c) => !c.trashed && c.archived);
  const trash = chats.filter((c) => c.trashed);
  const sortedProjects = [...projects].sort((a, b) => (b.job_count ?? 0) - (a.job_count ?? 0));

  return (
    <section className="flex w-[280px] shrink-0 flex-col border-r border-zinc-800/70 bg-zinc-950/40">
      <div className="flex items-center justify-between gap-2 px-3 pb-2 pt-3">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600" title="these chats are surface-scoped jobs — off the work board, fully auditable in their own timeline">
          chats · surface=&quot;chat&quot;
        </span>
        <button
          onClick={onNewChat}
          className="inline-flex items-center gap-1 rounded-md bg-zinc-100 px-2.5 py-1 text-[11px] font-semibold text-zinc-950 transition-colors hover:bg-white"
        >
          <Icon name="plus" size={13} /> new chat
        </button>
      </div>

      {/* projects — collapsible (the rail's group idiom); click a project to attach
          it to the active chat (it lands on the chat's meta + the model's prompt) */}
      {sortedProjects.length > 0 && (
        <div className="border-b border-zinc-800/70 px-3 pb-2">
          <GroupHead label="projects" count={sortedProjects.length} open={projOpen} onToggle={() => setProjOpen(!projOpen)} />
          {projOpen && (
            <div className="mt-1 flex max-h-44 flex-col gap-1 overflow-y-auto [scrollbar-width:thin]">
              {sortedProjects.map((p) => (
                <ProjectItem key={p.name} p={p} on={attachedProject === p.name} onToggle={() => onToggleProject(p.name)} />
              ))}
            </div>
          )}
        </div>
      )}

      <div className="flex flex-1 flex-col gap-2 overflow-y-auto px-3 pb-2 [scrollbar-width:thin]">
        {active.map((c) => (
          <ChatItem key={c.id} c={c} on={c.id === activeId} onOpen={onOpen} onAction={onAction} />
        ))}
        {active.length === 0 && archived.length === 0 && trash.length === 0 && (
          <div className="rounded-xl border border-dashed border-zinc-800 px-3 py-6 text-center text-[12px] leading-relaxed text-zinc-600">
            No chats yet — ask the work log on the right and the conversation lands here.
          </div>
        )}
      </div>

      {/* archived + trash — the locked mockup's two collapsible groups, bottom of the rail */}
      {(archived.length > 0 || trash.length > 0) && (
        <div className="border-t border-zinc-800/70 px-3 pb-3 pt-1.5">
          {archived.length > 0 && (
            <div>
              <GroupHead label="archived" count={archived.length} open={arcOpen} onToggle={() => setArcOpen(!arcOpen)} />
              {arcOpen && (
                <div className="mt-1 flex flex-col gap-2">
                  {archived.map((c) => (
                    <ChatItem key={c.id} c={c} on={c.id === activeId} onOpen={onOpen} onAction={onAction} />
                  ))}
                </div>
              )}
            </div>
          )}
          {trash.length > 0 && (
            <div className={archived.length > 0 ? "mt-1.5" : ""}>
              <GroupHead
                label="trash"
                count={trash.length}
                open={trashOpen}
                onToggle={() => setTrashOpen(!trashOpen)}
                hint="auto · 30 days"
              />
              {trashOpen && (
                <div className="mt-1 flex flex-col gap-2">
                  {trash.map((c) => (
                    <ChatItem key={c.id} c={c} on={c.id === activeId} onOpen={onOpen} onAction={onAction} />
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
