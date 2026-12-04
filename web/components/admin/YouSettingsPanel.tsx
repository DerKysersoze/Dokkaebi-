import { useEffect, useState } from "react";
import type { SettingRow } from "../../lib/api";
import { loadSwarm, saveSwarm, type SwarmView } from "../../lib/swarm";
import { applyTheme, type AppTheme } from "../../lib/theme";
import { inputCls, NumField, SectionError, SetRow, SourceChip, Tier, Toggle } from "./ui";

export function YouSettingsPanel({
  myBy, admDigestChainValue, chainEntries, putMine, setMyRows, err,
}: {
  myBy: Record<string, SettingRow>;
  admDigestChainValue?: unknown;
  chainEntries: string[];
  putMine: (key: string, value: boolean | number | string | null, revert?: () => void) => Promise<void>;
  setMyRows: React.Dispatch<React.SetStateAction<SettingRow[]>>;
  err: Record<string, string>;
}) {
  /* Swarm surface (deployment decision 4: the toggle lives in Admin for now).
     Per-browser preference in localStorage (lib/swarm.ts) — no server round-trip;
     AppShell reads it at mount, so it applies at the next board open. */
  const [surface, setSurface] = useState<SwarmView>("grid"); // grid is the default
  useEffect(() => {
    const s = loadSwarm();
    if (s.view) setSurface(s.view);
  }, []);
  const changeSurface = (v: SwarmView) => {
    setSurface(v);
    saveSwarm({ view: v });
  };

  return (
    <>
      <section id="board" className="mb-7 scroll-mt-20">
        <div className="mb-1 flex items-center gap-2.5">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Board & display</span>
          <Tier kind="you" />
        </div>
        <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">How the board opens for you — remembered between logins</h2>
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 py-1">
          <SetRow title="Theme" desc="Color scheme for the whole app — Dark (neutral gray, default) or Slate (cool blue-gray). Yours; remembered on the server. Applies immediately and at every login.">
            <select
              value={String(myBy.app_theme?.value ?? "dark")}
              onChange={(e) => {
                applyTheme(e.target.value as AppTheme); // live switch — no reload needed
                putMine("app_theme", e.target.value);
              }}
              className={inputCls}
            >
              <option value="dark">dark</option>
              <option value="slate">slate</option>
            </select>
            <SourceChip row={myBy.app_theme} />
          </SetRow>
          <SetRow title="Board surface" desc="How the work board opens: the grid (bucket/minicard view, default) or the classic board. Per-browser — applies at the next board open.">
            <select
              value={surface}
              onChange={(e) => changeSurface(e.target.value as SwarmView)}
              className={inputCls}
            >
              <option value="grid">grid (default)</option>
              <option value="board">board (classic)</option>
            </select>
          </SetRow>
          <SetRow title="Default status filter" desc="What the board opens on. (Saved now; the board will read it at open.)">
            <select
              value={String(myBy.board_default_filter?.value ?? "")}
              onChange={(e) => putMine("board_default_filter", e.target.value)}
              className={inputCls}
            >
              <option value="">all (default)</option>
              <option value="active">active</option>
              <option value="handoff">handoff</option>
              <option value="completed">completed</option>
              <option value="failed">failed</option>
            </select>
            <SourceChip row={myBy.board_default_filter} />
          </SetRow>
          <SetRow title="Group by workflow" desc="Cards cluster under their work type (code / debug / research…) instead of one flat grid.">
            <Toggle on={!!myBy.board_group_by_workflow?.value} onChange={(v) => putMine("board_group_by_workflow", v)} />
            <SourceChip row={myBy.board_group_by_workflow} />
          </SetRow>
          <SetRow title="Chat session cards" desc="The session cards at the top of the board (one per client connection). Visibility + how many show are yours; the full log, filters, and hide stay in Connections.">
            <Toggle on={!!myBy.sessions_strip_visible?.value} onChange={(v) => putMine("sessions_strip_visible", v)} />
            <NumField
              value={Number(myBy.sessions_strip_limit?.value ?? 4)}
              min={1} max={20} unit="cards"
              onCommit={(v) => putMine("sessions_strip_limit", v, () => setMyRows((r) => r.map((x) => x.key === "sessions_strip_limit" ? { ...x, value: Number(myBy.sessions_strip_limit?.value ?? 4) } : x)))}
            />
            <SourceChip row={myBy.sessions_strip_limit} />
          </SetRow>
        </div>
        <SectionError msg={err["app_theme"]} />
        <SectionError msg={err["board_default_filter"]} />
        <SectionError msg={err["board_group_by_workflow"]} />
        <SectionError msg={err["sessions_strip_visible"]} />
        <SectionError msg={err["sessions_strip_limit"]} />
      </section>

      <section id="digest-pref" className="mb-7 scroll-mt-20">
        <div className="mb-1 flex items-center gap-2.5">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Digest preference</span>
          <Tier kind="you" />
        </div>
        <h2 className="mt-1 mb-3 text-[15px] font-semibold text-zinc-100">Which brain summarizes your work</h2>
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 py-1">
          <SetRow
            title="Summarize my jobs with…"
            desc={<>Your first hop. If it's unavailable the worker falls down the deployment chain — you can't enable what the deployment hasn't provisioned.</>}
          >
            <select
              value={String(myBy.digest_pref?.value ?? "")}
              onChange={(e) => putMine("digest_pref", e.target.value)}
              className={`${inputCls} max-w-[260px]`}
            >
              <option value="">deployment default{admDigestChainValue ? ` · ${String(admDigestChainValue).split(",")[0].trim()}` : ""}</option>
              {chainEntries.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
            <SourceChip row={myBy.digest_pref} />
          </SetRow>
        </div>
        <SectionError msg={err["digest_pref"]} />
      </section>
    </>
  );
}
