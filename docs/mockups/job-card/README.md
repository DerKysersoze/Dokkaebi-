# Job-card mockups — “pick the composition”

> Status: **Phase 4 of [docs/workflow-job-cards.md](../workflow-job-cards.md)** · 2026-11-21
> Three static variants of the board job card, rendered with **real job data** so you can
> judge each on actual work — not lorem ipsum. Variant A is the composition already
> shipped in production; B and C are alternatives for a different emphasis.

Open any file directly in a browser (no build step):

| File | Variant | Emphasis |
|---|---|---|
| [variant-a-shipped.html](variant-a-shipped.html) | **A · Shipped** — balanced | everything on the card: badge, outcome, labeled strip, fact chips, count progress |
| [variant-b-rail.html](variant-b-rail.html) | **B · Rail** — dense | ~65% of A's height; shape as one proportional band; chips dropped |
| [variant-c-editorial.html](variant-c-editorial.html) | **C · Editorial** — outcome-first | the produced result reads as the headline; facts as key/value rows |

Shared assets: [shared.css](shared.css) (mirrors the live dashboard's design system),
[shared.js](shared.js) (**real data**: workspace `bionic`, 8 jobs exported from
`GET /api/v1/jobs` — debug ×3, research, writing, code, data, custom; one job left
*active* so every variant shows an in-progress card).

Regenerate the data: `python examples/export_card_mockup_data.py` (needs the gateway running).

---

## What each variant trades

| | A · shipped | B · rail | C · editorial |
|---|---|---|---|
| **Card height** | ~210 px | ~140 px | ~230 px |
| **Outcome (P2)** | one muted line, `◈` prefix | one line, clamped to 1 | tone-tinted panel — the star of the card |
| **Phase shape (P3)** | labeled chips sized by event count | single 8px band, counts on hover, legend below | slim labeled segments closing the card |
| **Facts (P4)** | chip row (`key value`) | dropped — the outcome line already carries them | key/value rows; long values stay readable |
| **Type badge (P1)** | icon + label chip in header | icon-only chip (saves width) | colored tab, top-left anchor |
| **Best for** | mixed-size boards, default board feel | 10+ cards / small screens / “scan 20 jobs” moments | review & management views where *what it produced* matters most |
| **Cost** | most info per card; heaviest at scale | least per-card context (hover needed for phase counts) | tallest; quiet on factless jobs (custom type shows almost nothing but task+strip) |

All three keep the same data plumbing — no new API, columns, or derivation.
Choosing B or C is a **pure presentation swap** in `web/app/page.tsx`:

- A → current `JobCard` + `<PhaseStrip>` + `Bar`;
- B → drop the facts row and `PhaseStrip`, add an 8px flex band (`.b-band`) — ~30 lines of CSS/JS;
- C → promote outcome to a panel, swap chips for key/value rows — same data props.

## Recommended decision

**Keep A as the default board card.** It is the composition approved in the plan
(“P1+P2+P3+P4, P5/P8 where applicable”), it survives factless `custom` jobs best,
and its labeled strip makes workflow shape legible without hover. B and C remain
valuable as *contexts*, not replacements:

- adopt **B** if the board routinely holds 10–20 cards or is viewed on a laptop — density wins;
- adopt **C** for a future “review / standup” board view where outcome prominence is the point.

If you pick B or C after clicking through, say which and I'll port it into
`web/app/page.tsx` (and keep A as an optional toggle if we want both).

## Notes on the data behind these cards

- The `data` job (“nightly usage rollup”) is intentionally **active at 55%** — it
  shows each variant's in-progress state: pulsing dot, live bar, no result phase.
- The three `debug` jobs demonstrate that two identical-looking statuses (completed)
  can carry different shapes: one spikes at `blocker`, another ends `artifacts → result`.
- Fact values are the agents' own logged words — e.g. research's `confidence: high`,
  debug's `root_cause` line — which is why C reads most naturally on fact-rich jobs.
