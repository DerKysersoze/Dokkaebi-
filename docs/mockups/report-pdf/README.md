# Dokkaebi — Report PDF Template (v1 mockup)

One canonical print/PDF template for all report levels. The examples below cover
**detailed** and **ludicrous** — the only levels offered (2026-11-27): the app's
level pickers (report drawer in `SwarmView.tsx` + `SwarmCard.tsx`) now offer
exactly these two (default `detailed`); `short`/`medium` were dropped as
redundant. The template renderer would still render an older archived
short/medium report through the same rules — it just can't be newly generated
from the UI anymore. These
mockups are the design target for the reporting redesign (see
`docs/reporting-template-redesign.txt` and `docs/TODO.txt` #1).

## Deliverables in this folder

| File | What |
|---|---|
| `../../web/public/report/report.css` | The template — light paper theme, print-first (A4 `@page`, mm spacing, print-safe palette) |
| `../../web/public/report/report.js` | Renderer: consumes `window.REPORT` (the exact payload of `GET /api/v1/projects/{name}/summaries/{id}` + project name), renders chrome + styled-markdown body |
| `detailed.html` / `ludicrous.html` | The two example levels, populated with **real archived reports** from `dokkaebi.db` |
Both examples use the **same project** ("Replace old dev logo (dokkaebi-logo-DEV-LOGO) with new dok_logo-live everywhere the logo is used"), 1w window, **5 of 5 jobs**, 28 events — freshly generated reports:

| `pdf/detailed.pdf` | **Stakeholder report** — `detailed` level, 1 page |
| `pdf/ludicrous.pdf` | **Full record / audit** — `ludicrous` level, 5 pages: project meta, goal history, **Collaborators**, per-job event log with formatted data blocks, handoff snapshots |
| `pdf/detailed-LETTER.pdf` | Same detailed report on **US Letter** (size proof) |
| `pdf/app-print-verify.pdf` | **App print-pipeline proof** (2026-11-28) — the exact document the drawer's 🖨 print / PDF button prints, rendered via `Page.printToPDF` on the live iframe's `srcDoc` |
| `../../web/public/report/logo.js` | Logo inlined as a data URI (256px source, displayed at 48px, from `Images/Logos/dok_logo-live.png`) — self-contained, no file-path fragility |
| `make-pdf.mjs` | Headless-Edge CDP renderer: `node make-pdf.mjs <in.html> <out.pdf> "<footer left>" [a4\|letter]` |

`pdf/*-vN.pdf` are per-review-round snapshots (the editor caches by path, so each
round gets a fresh name) — superseded by the non-suffixed files; safe to delete
once review is final.

## Design rules (the contract all reports follow)

1. **Chrome is always the same** — brand band (eyebrow + project title + goal band +
   logo), accountability meta strip (`level · window · model · jobs · events · by · when`,
   per `docs/swarm-v2.md` R1c), and end-of-report line. This is the "one template" rule.
2. **The body is styled markdown** — whatever the LLM wrote (or the offline template
   produced) renders through the same typography rules. No report is special-cased.
3. **The first H1 is normalized away** — the header band already carries
   project + level + window; re-printing the markdown H1 would be redundant.
   (Documented template rule, applied in `report.js`.)
4. **Micro-styling is pattern-safe only** — `job·<hex>` → mono chip, bare status
   words (`completed`, `failed`, …) → semantic status chip, `status: N` lines →
   chip + count. Everything else renders as plain styled text. Nothing is
   re-interpreted semantically beyond these exact literal patterns.
5. **Print hygiene** — `break-inside: avoid` on list items, `break-after: avoid`
   on headings, page numbers in the footer (`Page X of Y`), A4 `@page` margins
   mirrored in the CDP renderer so *browser "Save as PDF" and the mockup renderer
   produce the same layout*.
6. **Job cards (detailed level) — the user-specified format, one block per job
   with a rule between jobs:**
   1. **Job & job id** — full task name (never truncated) + the `job·<id>` chip
   2. **Type & status** — e.g. `code · COMPLETED` (status as a semantic chip)
   3. **Agent / user** that created it — e.g. `bionic-agent`
   The id chip deep-links to the job page (`http://localhost:3000/job/<full-uuid>`,
   the app's own `/job/[id]` route). Reports carry only 8-char short ids, so the
   renderer consumes a short→full map (`window.JOB_LINKS`, resolved from the DB at
   build time here; from the API in phase 2). A chip without a mapping renders
   plain (unlinked). Base URL is configurable via `window.JOB_BASE_URL`.
   The markdown's `last: …` note is **not** part of this format (dropped by user
   decision, 2026-11-27) — the renderer consumes the line so it never renders.
7. **Project bubble link** — the header title is a link to the project's swarm
   bubble: `http://localhost:3000/?project=<name>` (marked with an accent ↗).
   **Implemented** (2026-11-27, approved): `SwarmView.tsx` has a deep-link effect
   that reads `?project=` on load — it waits for the boot fit + async project
   load, switches boards if the target lives on another one (delivered/archived),
   then calls `openHub(c)`; unknown names get a "no project …" toast instead of
   a hang. Verified in the live app (headless CDP): hit → bubble opens with
   panel ("open — 5 jobs"), miss → toast + plain board, plain load → unchanged.
   **One-shot** (2026-11-28, user-requested): `?project=` is a command, not
   persistent state — the effect strips it from the URL (`history.replaceState`)
   the moment it is consumed (bubble opened or miss surfaced), so closing the
   bubble, switching views (the swarm/board toggle remounts `SwarmView` and
   would re-fire a persisted link), or reloading can no longer re-force the
   bubble open. Verified in the live app: hit → URL clean, view switch +
   reload → bubble NOT re-opened, miss → toast + URL clean.
8. **Human-readable raw data** — event lines ending in `| data={json}` render the
   JSON as a key/value block (flat objects) or a pretty code block (nested / unparseable,
   e.g. 500-char-truncated payloads) instead of inline raw text.
9. **Heading aliases** — `Shared with` renders as **Collaborators** (and any
   future mapping in `HEADING_ALIASES` in `report.js`). Applied at render time;
   archived markdown is never rewritten.
10. **Cost is level-aware** — the trailing `$x.xxxx` on job cards is dropped at the
    **detailed** (stakeholder) level — not needed for leadership; the **ludicrous**
    full record keeps tokens + cost by design.

## Configuration

| Setting | Where | Options |
|---|---|---|
| Accent | `report.css` `:root` `--accent` vars, or `<html data-theme="mono">` | **`accent` (default)** = app cyan, print-safe (`#0e7490` family) · **`mono`** = standard white / neutral grayscale |
| Paper size | `make-pdf.mjs` arg (`a4`/`letter`) + CSS `@page` | A4 (primary), US Letter (supported) |
| Logo | `logo.js` → `window.LOGO_DATAURI` (fallback `report.js` `LOGO_SRC`) | inlined 256px data URI of `Images/Logos/dok_logo-live.png` (displayed at 48px) |
| Job link base | `window.JOB_BASE_URL` (per-page) or `report.js` default | `http://localhost:3000` (web app, `/job/[id]` route) |
| Status palette | `report.css` `--ok/--run/--fail/--wait` | semantic, independent of accent |

To preview a level in a browser: open the HTML file (e.g. `detailed.html`) — it renders
identically to the PDF (same CSS `@page` margins).

## Phase 2 — DONE (2026-11-28)

Wired into the real app (client-side, per the locked Q7 decision — zero server
cost). The template files live **once**, in `web/public/report/` (app runtime
assets; the mockup HTMLs above reference that single copy):

1. **`web/components/report/ReportPDF.tsx`** — renders an archived report as an
   iframe whose `srcDoc` is a standalone document loading exactly these template
   files (`/report/report.css` + `logo.js` + `report.js`). Document title
   `Dokkabī report — {project} — {level}` becomes the browser's default
   "Save as PDF" filename. Payload is `window.REPORT = { project, meta,
   markdown }` (the flat API summary, so `range_from/range_to` survive),
   `window.JOB_LINKS` (short8→full UUID, built in `SwarmView.tsx` from the
   shell's job list — a superset, so shared-in jobs link too),
   `window.JOB_BASE_URL = location.origin`.
2. **`SwarmView.tsx` report drawer** — the raw-`<pre>` view is replaced by the
   live template preview (`<ReportPDF key={report.id}>`), so the user sees the
   deliverable before printing. `🖨 print / PDF` now calls the component's
   `print()` → `iframe.contentWindow.print()` (browser "Save as PDF", A4
   `@page`), disabled until the iframe finishes rendering.
3. **Links navigate the app, not the iframe** — a click interceptor in the
   iframe document routes report links (project bubble `/?project=…`, job pages
   `/job/<uuid>`) to `window.top`; in a printed PDF they stay absolute
   hyperlinks.
4. **Job links** — resolved client-side from the shell's jobs (item 4 above
   satisfied without an API endpoint); the deep-link effect (item 5) resolves
   the bubble target.
5. **Accent config** — shipped with the `accent` default; the `mono` theme is
   already in `report.css` (`data-theme="mono"`) for a follow-up toggle.
6. **`.md` / `.json` exports unchanged.**

Verified live (headless Edge CDP, 2026-11-28): drawer → generate → template
renders in the iframe (logo naturalWidth 256, 5 job cards, 5 absolute
`/job/<uuid>` deep-links, bubble link, footer); job-link click navigates the
parent app to the job page; print pipeline exercised via `Page.printToPDF`
(`preferCSSPageSize` → template `@page` A4) on the exact iframe document —
output PDF passes 18/18 content checks (pypdf): title/goal/meta strip, 5
three-line job cards, no `last:`, no cost, no raw `data={`.

## Phase 2 (original plan, for the record)

Wire the real app to this template (client-side, per the locked Q7 decision —
zero server cost):

1. Move `report.css` + `report.js` into `web/` (e.g. `web/components/report/`).
2. In `web/components/swarm/SwarmView.tsx`, replace the raw-`<pre>` report view
   (line ~1924) with the template renderer fed by the existing
   `api.summaryGet()` payload (`{ project, meta, markdown }`).
3. Replace the bare `window.print()` (line ~1928) with: render the report into a
   dedicated print container → `window.print()` (browser "Save as PDF"), or
   `make-pdf.mjs`-style CDP render for a server/offline PDF export option.
4. **Job links in the app:** resolve short→full job ids client-side (the app
   already knows full ids from the board/API) and set `window.JOB_LINKS` before
   rendering; base URL = current origin. In a standalone PDF export, resolve via
   the API (e.g. extend `summary_view` or a small `POST /summaries/{id}/job-ids`
   lookup).
5. **Project bubble deep-link support — DONE (2026-11-27):** implemented in
   `SwarmView.tsx` (deep-link effect after the `[board]` fit effect — ordering
   matters: the open framing's rAF must land after any board-switch `doFit`).
   Tested live: hit/miss/plain cases all pass.
6. Accent config: a small settings key (e.g. `report.theme = accent|mono`) —
   or hard-default `accent` and add the toggle in a follow-up. → shipped
   default `accent`; `mono` ready in CSS (see DONE section above).
7. Keep `.md` / `.json` exports unchanged. → done.
