"use client";

/**
 * Thread — the right pane of the harness (mockup `docs/mockups/harness`,
 * `.thread`). Renders a chat as an ordered run of blocks — user/assistant
 * bubbles (the P2 message lane from `job/EventCard.tsx`), violet tool-call
 * chips (EVENT_META.tool_call), the quiet mono usage footer, and the amber
 * model-down note. While a turn is in flight it renders the LIVE block
 * (pending → resolved tool chips, streaming text + caret, usage on finish).
 *
 * Citations: the model is told to cite as `(job·<id>)` / `job <id> · seq N`;
 * `CitedText` turns those into sky deep-links into the job timeline
 * (short ids resolved against the board's job list; full uuids link directly).
 */
import { useEffect, useRef } from "react";
import { HarnessChatDetail, HarnessTurn, HarnessTool, HarnessUsage } from "../../lib/api";

export type LiveTool = {
  id: string;
  name: string;
  args: string;
  status: "pending" | "ok" | "err";
  preview?: string;
};
export type LiveState = {
  userText: string;
  model: string | null; // entry id from the `model` event (null until it streams)
  text: string;
  tools: LiveTool[];
  usage: { prompt: number; completion: number; total: number } | null;
  warns: string[];
  error: string | null;
  finish: string | null;
};

const t = (iso?: string | null) =>
  iso ? new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : "";

const isUuid = (s: string) => /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/.test(s);

// `job` + separator (· space :) + a short-hex or uuid id, optional `· seq N`.
const CITE = /(job[·:\s]\s*([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{3,8}){0,4}))(?:\s*[·,]\s*seq\s*(\d+))?/g;
// inline **bold** · *italic* · `code` inside a non-citation segment
const INLINE = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g;

function inlineNodes(seg: string, keyBase: number): React.ReactNode[] {
  const out: React.ReactNode[] = [];
  let last = 0;
  let k = keyBase;
  let m: RegExpExecArray | null;
  const re = new RegExp(INLINE.source, "g");
  while ((m = re.exec(seg))) {
    if (m.index > last) out.push(seg.slice(last, m.index));
    const tok = m[1];
    if (tok.startsWith("**")) out.push(<b key={k++}>{tok.slice(2, -2)}</b>);
    else if (tok.startsWith("`")) out.push(<code key={k++}>{tok.slice(1, -1)}</code>);
    else out.push(<i key={k++}>{tok.slice(1, -1)}</i>);
    last = m.index + tok.length;
  }
  if (last < seg.length) out.push(seg.slice(last));
  return out;
}

function CitedText({ text, resolveJob }: { text: string; resolveJob: (id: string) => string | null }) {
  const out: React.ReactNode[] = [];
  let last = 0;
  let k = 0;
  let m: RegExpExecArray | null;
  const re = new RegExp(CITE.source, "g");
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(...inlineNodes(text.slice(last, m.index), 1000 + k * 97));
    const short = m[2];
    const full = resolveJob(short) || (isUuid(short) ? short : null);
    const label = `job ${short}${m[3] ? " · seq " + m[3] : ""}`;
    out.push(
      full ? (
        <a key={k++} href={"/job/" + full} className="text-sky-300 hover:underline" title="open the job timeline">
          {label}
        </a>
      ) : (
        <span key={k++} className="text-zinc-400">
          {label}
        </span>
      ),
    );
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(...inlineNodes(text.slice(last), 2000));
  return <>{out}</>;
}

function ModelChip({ label, evidence }: { label: string; evidence?: boolean }) {
  return (
    <span
      className="ml-1 inline-flex items-center gap-1 rounded border border-zinc-700 bg-zinc-900 px-1.5 py-px text-[10px] text-zinc-400"
      title={label}
    >
      {evidence ? "no model · evidence-only" : label}
    </span>
  );
}

function ToolChip({ name, args, status, preview }: { name: string; args?: string; status: "pending" | "ok" | "err"; preview?: string }) {
  const res =
    status === "pending" ? "…" : status === "err" ? "failed" : preview || "ok";
  return (
    <div
      className={`flex max-w-[85%] flex-wrap items-center gap-2 self-start rounded-[10px] border px-3.5 py-2 ${
        status === "pending" ? "border-zinc-800 bg-zinc-950/60" : "border-zinc-800/80 bg-zinc-950/40"
      }`}
    >
      <span
        className={`inline-flex items-center gap-1 rounded border px-1.5 py-px text-[10px] font-medium ${
          status === "err"
            ? "border-rose-500/30 bg-rose-500/5 text-rose-300"
            : "border-violet-400/30 bg-violet-400/5 text-violet-300"
        } ${status === "pending" ? "animate-pulse" : ""}`}
      >
        <span aria-hidden>⚙</span> tool call
      </span>
      <span className="font-mono text-[11px] text-zinc-300">{name}</span>
      {args ? <span className="max-w-[40ch] truncate font-mono text-[10.5px] text-zinc-600" title={args}>{args}</span> : null}
      <span className={`text-[11.5px] ${status === "err" ? "text-rose-300" : "text-zinc-500"}`} title={preview || undefined}>
        → {res}
      </span>
    </div>
  );
}

function UsageFooter({ model, tin, tout, tools, extra }: { model: string; tin: string; tout: string; tools: number; extra?: string }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 self-end px-0.5 font-mono text-[10.5px] text-zinc-600">
      <span className="text-zinc-500">{model}</span>
      <span>
        <b className="font-medium text-zinc-500">{tin}</b> in · <b className="font-medium text-zinc-500">{tout}</b> out
      </span>
      <span>
        {tools} tool call{tools === 1 ? "" : "s"}
      </span>
      {extra ? <span>{extra}</span> : null}
    </div>
  );
}

function Note({ children }: { children: React.ReactNode }) {
  return (
    <div className="max-w-[85%] self-start rounded-md border-l-[3px] border-amber-400/60 bg-amber-400/10 px-3 py-2 text-[13px] leading-relaxed text-amber-100/90">
      {children}
    </div>
  );
}

// ---------------------------------------------------------------- record blocks

type Block =
  | { kind: "user"; seq: number; text: string; at: string }
  | { kind: "assistant"; seq: number; text: string; at: string }
  | { kind: "tool"; seq: number; name: string; args: string; preview: string; at: string }
  | { kind: "usage"; seq: number; model: string; tin: string; tout: string; tools: number; extra: string };

function recordBlocks(d: HarnessChatDetail): Block[] {
  const b: Block[] = [];
  for (const tu of d.turns as HarnessTurn[]) {
    if (tu.role === "user" || tu.role === "assistant") b.push({ kind: tu.role, seq: tu.seq, text: tu.text, at: tu.at });
  }
  for (const tl of d.tools as HarnessTool[]) {
    b.push({ kind: "tool", seq: tl.seq, name: tl.name, args: tl.arguments || "", preview: tl.result_preview || "ok", at: tl.at });
  }
  // per-round tool count: the tool calls that landed between the previous
  // usage line and this one (seq order — tool events precede their round's log)
  const usages = [...(d.usage as HarnessUsage[])].sort((x, y) => x.seq - y.seq);
  for (let i = 0; i < usages.length; i++) {
    const u = usages[i];
    const prev = i > 0 ? usages[i - 1].seq : -1;
    const tools = b.filter((x) => x.kind === "tool" && x.seq > prev && x.seq <= u.seq).length;
    b.push({
      kind: "usage",
      seq: u.seq,
      model: u.model || "auto",
      tin: u.prompt != null ? String(u.prompt) : "—",
      tout: u.completion != null ? String(u.completion) : "—",
      tools,
      extra: u.round != null ? `round ${u.round}` : "",
    });
  }
  b.sort((x, y) => x.seq - y.seq);
  return b;
}

// ---------------------------------------------------------------- live block

function LiveBlock({ live, modelLabel, resolveJob }: { live: LiveState; modelLabel: (id: string | null) => string; resolveJob: (id: string) => string | null }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.scrollIntoView({ block: "nearest" });
  }, [live.text, live.tools.length]);
  const streaming = live.finish == null;
  const usedLabel = live.model ? modelLabel(live.model) : "…";
  const evidence = live.finish === "offline";
  return (
    <div ref={ref} className="flex flex-col gap-3">
      <div className="max-w-[85%] self-start">
        <div className="rounded-[10px] rounded-tl-sm border border-zinc-700/70 bg-zinc-900/70 px-3.5 py-2.5">
          <div className="mb-1 flex items-center gap-2">
            <span className="text-[10px] font-bold uppercase tracking-wider text-zinc-500">you</span>
          </div>
          <div className="whitespace-pre-wrap break-words text-[13.5px] leading-[1.65] text-zinc-300">{live.userText}</div>
        </div>
      </div>
      {live.tools.map((tc) => (
        <ToolChip key={tc.id} name={tc.name} args={tc.args} status={tc.status} preview={tc.preview} />
      ))}
      {live.warns.map((w, i) => (
        <Note key={i}>{w}</Note>
      ))}
      {live.error && <Note>{live.error}</Note>}
      {(live.text || streaming) && (
        <div className="max-w-[85%] self-end">
          <div className="rounded-[10px] rounded-tr-sm border border-emerald-500/25 bg-emerald-500/10 px-3.5 py-2.5">
            <div className="mb-1 flex flex-wrap items-center gap-2">
              <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-300/90">assistant</span>
              {live.model ? <ModelChip label={usedLabel} evidence={evidence} /> : null}
            </div>
            <div className="whitespace-pre-wrap break-words text-[13.5px] leading-[1.65] text-zinc-200">
              <CitedText text={live.text} resolveJob={resolveJob} />
              {streaming && <span className="ml-0.5 inline-block h-[13px] w-[7px] animate-pulse bg-emerald-400 align-text-bottom" />}
            </div>
          </div>
        </div>
      )}
      {!live.text && !streaming && live.finish && (
        <div className="max-w-[85%] self-end text-[11.5px] italic text-zinc-600">
          no answer text — the model finished the round without a reply
        </div>
      )}
      {live.finish && live.usage ? (
        <UsageFooter
          model={evidence ? "no model · evidence-only" : usedLabel}
          tin={String(live.usage.prompt)}
          tout={String(live.usage.completion)}
          tools={live.tools.length}
          extra={evidence ? "evidence-only" : live.finish}
        />
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------- the thread

export function Thread({
  record,
  live,
  busy,
  modelLabel,
  resolveJob,
  empty,
}: {
  record: HarnessChatDetail | null;
  live: LiveState | null;
  busy: boolean;
  modelLabel: (id: string | null) => string;
  resolveJob: (id: string) => string | null;
  empty: React.ReactNode; // the new-chat hero (passed in — it owns the suggest→send wiring)
}) {
  const ref = useRef<HTMLDivElement>(null);
  const blocks = record ? recordBlocks(record) : [];
  useEffect(() => {
    const el = ref.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [blocks.length, live?.text, live?.tools.length, record?.id]);

  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div ref={ref} className="flex flex-1 flex-col gap-3 overflow-y-auto px-5 pb-3 pt-5 [scrollbar-width:thin]">
        {blocks.length === 0 && !live ? (
          <div className="m-auto w-full max-w-[460px]">{empty}</div>
        ) : (
          <>
            {blocks.map((b, i) => {
              if (b.kind === "user")
                return (
                  <div key={i} className="max-w-[85%] self-start">
                    <div className="rounded-[10px] rounded-tl-sm border border-zinc-700/70 bg-zinc-900/70 px-3.5 py-2.5">
                      <div className="mb-1 flex items-center gap-2">
                        <span className="text-[10px] font-bold uppercase tracking-wider text-zinc-500">you</span>
                        <span className="font-mono text-[10.5px] text-zinc-600">#{b.seq}</span>
                        <span className="text-[10.5px] text-zinc-600">{t(b.at)}</span>
                      </div>
                      <div className="whitespace-pre-wrap break-words text-[13.5px] leading-[1.65] text-zinc-300">{b.text}</div>
                    </div>
                  </div>
                );
              if (b.kind === "assistant")
                return (
                  <div key={i} className="max-w-[85%] self-end">
                    <div className="rounded-[10px] rounded-tr-sm border border-emerald-500/25 bg-emerald-500/10 px-3.5 py-2.5">
                      <div className="mb-1 flex flex-wrap items-center gap-2">
                        <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-300/90">assistant</span>
                        <span className="font-mono text-[10.5px] text-zinc-600">#{b.seq}</span>
                        <span className="text-[10.5px] text-zinc-600">{t(b.at)}</span>
                      </div>
                      {b.text ? (
                        <div className="whitespace-pre-wrap break-words text-[13.5px] leading-[1.65] text-zinc-200">
                          <CitedText text={b.text} resolveJob={resolveJob} />
                        </div>
                      ) : (
                        <div className="text-[11.5px] italic text-zinc-600">
                          no answer text — the model finished the round without a reply
                        </div>
                      )}
                    </div>
                  </div>
                );
              if (b.kind === "tool")
                return <ToolChip key={i} name={b.name} args={b.args} status="ok" preview={b.preview} />;
              return <UsageFooter key={i} model={b.model} tin={b.tin} tout={b.tout} tools={b.tools} extra={b.extra} />;
            })}
            {live && <LiveBlock live={live} modelLabel={modelLabel} resolveJob={resolveJob} />}
          </>
        )}
      </div>
    </section>
  );
}
