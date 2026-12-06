"use client";

/**
 * Model picker — the Seg-idiom control in the harness surface bar (mockup
 * `docs/mockups/harness`, `.seg`): `auto` (the fallback chain) + the
 * provisioned entries, each with a readiness dot — emerald for a local
 * endpoint (always reachable when it's up), zinc for a cloud entry.
 *
 * Honest readiness: we do NOT claim "up" without a probe (the local server's
 * CORS makes a browser-side ping unreliable). The dot says what we DO know —
 * local vs. cloud. A genuinely down model surfaces as the amber note in the
 * thread when a turn is attempted, not as a fake green pill.
 */
import { HarnessModel } from "../../lib/api";

export function ModelPicker({
  models,
  value,
  onChange,
}: {
  models: HarnessModel[];
  value: string;
  onChange: (v: string) => void;
}) {
  const items: { id: string; label: string; local: boolean; keyMissing: boolean }[] = [
    { id: "auto", label: "auto", local: false, keyMissing: false },
    ...models.map((m) => ({ id: m.id, label: m.label, local: m.local, keyMissing: m.key_required && !m.key_configured })),
  ];
  return (
    <span
      className="flex items-center gap-0.5 rounded-lg border border-zinc-800 bg-zinc-950/70 p-0.5"
      role="group"
      aria-label="model"
    >
      {items.map((it) => {
        const on = value === it.id;
        return (
          <button
            key={it.id}
            onClick={() => onChange(it.id)}
            aria-pressed={on}
            className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs transition-colors ${
              on ? "bg-zinc-100 font-semibold text-zinc-950" : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                on
                  ? it.local
                    ? "bg-emerald-500"
                    : "bg-zinc-800"
                  : it.local
                    ? "bg-emerald-400"
                    : it.keyMissing
                      ? "bg-amber-500/80"
                      : "bg-zinc-600"
              }`}
              title={
                it.local
                  ? "local endpoint"
                  : it.id === "auto"
                    ? "fallback chain"
                    : it.keyMissing
                      ? "cloud entry — API key not configured (add it under Admin → Models & digests → Provider API keys)"
                      : "cloud entry"
              }
            />
            {it.label}
          </button>
        );
      })}
    </span>
  );
}
