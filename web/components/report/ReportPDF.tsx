"use client";

/**
 * ReportPDF — renders an archived project report as the approved PDF template
 * (web/public/report/{report.css,report.js,logo.js}) inside an iframe, and
 * exposes print() → iframe.contentWindow.print() (browser "Save as PDF", A4).
 *
 * Why an iframe: the iframe document is a standalone HTML page that loads the
 * EXACT same template files the mockups render, so the print output is
 * byte-identical to the approved deliverables (docs/mockups/report-pdf). No
 * print-CSS portals, no app-UI bleed — the template is the whole document.
 *
 * Data contract (report.js): window.REPORT = { project, meta, markdown },
 * window.JOB_LINKS = { short8: fullUUID }, window.JOB_BASE_URL, and
 * window.LOGO_DATAURI (logo.js). Links inside the report (project bubble,
 * job pages) navigate the parent app via a click interceptor, not the iframe.
 */
import { forwardRef, useImperativeHandle, useMemo, useRef, useState } from "react";
import type { ProjectSummary } from "../../lib/api";

export type ReportPDFHandle = {
  print: () => void;
};

type Props = {
  report: ProjectSummary; // flat meta + markdown, straight from the API
  project: string; // project name (report title / deep link target)
  jobLinks: Record<string, string>; // job short id (first 8 hex) → full UUID
  onReady?: () => void;
};

const esc = (s: string) =>
  String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

/** JSON that is safe to inline inside a <script> tag — no `</script>` breakout. */
const safeJson = (v: unknown) => JSON.stringify(v).replace(/</g, "\\u003c");

function buildDoc(project: string, report: ProjectSummary, jobLinks: Record<string, string>): string {
  // The API payload is flat meta + markdown; report.js wants { project, meta, markdown }.
  // Spread keeps runtime-only fields (range_from/range_to for custom windows) intact.
  const { markdown, ...meta } = report;
  const origin = typeof window !== "undefined" && window.location?.origin ? window.location.origin : "";
  const title = `Dokkabī report — ${project} — ${report.level}`; // → default "Save as PDF" filename
  return `<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>${esc(title)}</title>
<link rel="stylesheet" href="/report/report.css">
<script>
window.REPORT = ${safeJson({ project, meta, markdown })};
window.JOB_LINKS = ${safeJson(jobLinks)};
${origin ? `window.JOB_BASE_URL = ${safeJson(origin)};` : ""}
</script>
</head>
<body>
<script src="/report/logo.js"></script>
<script src="/report/report.js"></script>
<script>
/* In-app preview: report links (project bubble / job pages) navigate the PARENT
   app, not the iframe. In a printed PDF they stay absolute hyperlinks. */
document.addEventListener("click", function (e) {
  var a = e.target && e.target.closest ? e.target.closest("a[href]") : null;
  if (!a) return;
  e.preventDefault();
  try { window.top.location.href = a.href; }
  catch (err) { window.open(a.href, "_blank"); }
}, true);
</script>
</body>
</html>`;
}

export const ReportPDF = forwardRef<ReportPDFHandle, Props>(function ReportPDF(
  { report, project, jobLinks, onReady },
  ref
) {
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [ready, setReady] = useState(false);

  const html = useMemo(() => buildDoc(project, report, jobLinks), [project, report, jobLinks]);

  useImperativeHandle(
    ref,
    () => ({
      print: () => {
        const w = iframeRef.current?.contentWindow;
        if (!w) return;
        w.focus();
        w.print(); // browser print dialog for the template document → "Save as PDF"
      },
    }),
    []
  );

  return (
    <iframe
      ref={iframeRef}
      title="Dokkabī report preview"
      srcDoc={html}
      onLoad={() => {
        setReady(true);
        onReady?.();
      }}
      className="h-[460px] w-full rounded-lg border border-zinc-800 bg-white"
    />
  );
});
