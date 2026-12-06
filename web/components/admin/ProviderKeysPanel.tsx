"use client";

/**
 * Provider API keys — the "Models & digests" block of the admin console
 * (docs/models-keys-plan.md, decisions locked 2026-12-04).
 *
 * WRITE-ONLY by design (D6): inputs are never prefilled and the server never
 * echoes a value back — the status view carries set/source/updated_at only.
 * Admin-gated (D4): members see disabled rows and no fetch (they learn nothing,
 * not even whether a key is set). Saved keys win over the env vars, and the
 * change applies at decision time — no restart (D3).
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ProviderKeyStatus, ProviderKeysView } from "../../lib/api";
import { SetRow, SectionError, fmt, inputCls } from "./ui";

const PROVIDERS: { id: string; title: string; placeholder: string; desc: string }[] = [
  {
    id: "openai",
    title: "OpenAI API key",
    placeholder: "sk-…",
    desc: "The digest chain's OpenAI hop, harness cloud chat, and semantic-search embeddings. Write-only — stored encrypted server-side, never echoed.",
  },
  {
    id: "anthropic",
    title: "Anthropic API key",
    placeholder: "sk-ant-…",
    desc: "The digest chain's Anthropic hop and harness cloud chat. Write-only — stored encrypted server-side, never echoed.",
  },
];

const btn =
  "rounded-md border border-zinc-700 px-2 py-1 text-[11px] text-zinc-300 transition-colors hover:border-zinc-500 hover:text-zinc-100 disabled:opacity-40";

function SourceChip({ st }: { st?: ProviderKeyStatus }) {
  const source = st?.source ?? "none";
  const title =
    source === "saved"
      ? "saved in the app — wins over the env var"
      : source === "env"
        ? "coming from the environment (ops default) — saving here overrides it"
        : "no key configured — the digest chain skips this provider";
  return (
    <span
      title={title}
      className={`rounded border px-1.5 py-px text-[9.5px] font-bold uppercase tracking-wider ${
        source === "saved"
          ? "border-emerald-400/40 bg-emerald-400/10 text-emerald-300"
          : source === "env"
            ? "border-zinc-600 bg-zinc-900 text-zinc-400"
            : "border-zinc-800 bg-zinc-950 text-zinc-600"
      }`}
    >
      {source === "none" ? "unset" : source}
    </span>
  );
}

export function ProviderKeysPanel({ isAdmin, onView }: { isAdmin: boolean; onView?: (v: ProviderKeysView | null) => void }) {
  const [view, setView] = useState<ProviderKeysView | null>(null);
  // Stable ref — the parent may pass a fresh closure each render; we never want
  // that to retrigger the load effect.
  const onViewRef = useRef(onView);
  onViewRef.current = onView;
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [tested, setTested] = useState<Record<string, { ok: boolean; detail: string } | null>>({});
  const [busy, setBusy] = useState<string>("");
  const [err, setErr] = useState<string>("");

  const load = useCallback(async () => {
    try {
      const v = await api.providerKeys();
      setView(v);
      onViewRef.current?.(v);
      setErr("");
    } catch (e: any) {
      setErr(e.message || String(e));
    }
  }, []);

  useEffect(() => {
    if (isAdmin) load(); // members never fetch — D4
  }, [isAdmin, load]);

  async function put(payload: Record<string, string | null>, id: string) {
    setBusy(id);
    try {
      const v = await api.putProviderKeys(payload);
      setView(v);
      onViewRef.current?.(v);
      setDrafts((d) => ({ ...d, [id]: "" }));
      setTested((t) => ({ ...t, [id]: null }));
      setErr("");
    } catch (e: any) {
      setErr(/403/.test(String(e.message)) ? "admin role required (users.is_admin)" : e.message || String(e));
    } finally {
      setBusy("");
    }
  }

  async function test(id: string) {
    setBusy(id);
    try {
      setTested((t) => ({ ...t, [id]: null }));
      const r = await api.testProviderKey(id);
      setTested((t) => ({ ...t, [id]: r }));
      setErr("");
    } catch (e: any) {
      setErr(e.message || String(e));
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="mb-4">
      <div className="mb-1 flex flex-wrap items-center gap-2 px-0.5">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-600">Provider API keys</span>
        {view && !view.encrypted && (
          <span
            title="No master key and no writable key file — values are stored in plaintext. Set DOKKAEBI_SECRETS_MASTER_KEY (or fix the keyfile permissions) to encrypt at rest."
            className="rounded border border-amber-400/40 bg-amber-400/10 px-1.5 py-px text-[9.5px] font-bold uppercase tracking-wider text-amber-300"
          >
            plaintext mode
          </span>
        )}
        {view?.updated_at && <span className="text-[10.5px] text-zinc-600">updated {fmt(view.updated_at)}</span>}
      </div>
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 py-1">
        {PROVIDERS.map((p) => {
          const st = view?.providers?.[p.id];
          const isBusy = busy === p.id;
          const tr = tested[p.id];
          const draft = (drafts[p.id] || "").trim();
          return (
            <SetRow key={p.id} title={p.title} desc={p.desc} disabled={!isAdmin}>
              {isAdmin ? (
                <SourceChip st={st} />
              ) : (
                <span className="rounded border border-violet-400/40 bg-violet-400/10 px-1.5 py-px text-[9.5px] font-bold uppercase tracking-wider text-violet-300">
                  admin only
                </span>
              )}
              <input
                type="password"
                value={drafts[p.id] || ""}
                disabled={!isAdmin || isBusy}
                placeholder={isAdmin ? `${p.placeholder} — paste to set` : "admin only"}
                autoComplete="new-password"
                onChange={(e) => setDrafts((d) => ({ ...d, [p.id]: e.target.value }))}
                onKeyDown={(e) => e.key === "Enter" && isAdmin && !!draft && put({ [p.id]: draft }, p.id)}
                className={`${inputCls} w-[200px] font-mono`}
              />
              <button onClick={() => put({ [p.id]: draft }, p.id)} disabled={!isAdmin || isBusy || !draft} className={btn} title="save — replaces any saved key; clearing falls back to the env var">
                save
              </button>
              {st?.saved && (
                <button onClick={() => put({ [p.id]: null }, p.id)} disabled={isBusy} className={`${btn} hover:border-rose-500/60 hover:text-rose-300`} title="clear the saved key — resolution falls back to the env var">
                  clear
                </button>
              )}
              {st?.set && (
                <button onClick={() => test(p.id)} disabled={isBusy} className={btn} title="$0 models-list ping — proves the effective key (saved or env) works">
                  test
                </button>
              )}
              {tr && (
                <span className={`max-w-[260px] truncate text-[11px] ${tr.ok ? "text-emerald-300" : "text-rose-300"}`} title={tr.detail}>
                  {tr.ok ? "✓ works" : "✗"} {tr.detail}
                </span>
              )}
            </SetRow>
          );
        })}
      </div>
      <SectionError msg={err} />
    </div>
  );
}