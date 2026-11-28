#!/usr/bin/env node
/* ============================================================
   Dokkaebi report mockup — headless Edge → PDF via CDP.
   Usage:
     node make-pdf.mjs "<in.html>" "<out.pdf>" "<footer left text>" [a4|letter]
   ============================================================ */
"use strict";

import { spawn } from "node:child_process";
import { setTimeout as sleep } from "node:timers/promises";
import { writeFileSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { pathToFileURL } from "node:url";

const EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const [inHtml, outPdf, footerLeft = "Dokkabī — Project report", size = "a4"] = process.argv.slice(2);
if (!inHtml || !outPdf) { console.error("usage: make-pdf.mjs <in.html> <out.pdf> [footer-left] [a4|letter]"); process.exit(2); }

// CDP Page.printToPDF takes NUMBERS IN INCHES.
const IN = (mm) => mm / 25.4;
const SIZES = {
  a4:     { paperWidth: IN(210), paperHeight: IN(297) },
  letter: { paperWidth: 8.5,    paperHeight: 11 },
};
const M = { marginTop: IN(12), marginBottom: IN(15), marginLeft: IN(13), marginRight: IN(13) };
const SIDE = "13mm"; // CSS inside the footer template (HTML), so mm is fine there

const PORT = 9300 + Math.floor(Math.random() * 600);
const dataDir = mkdtempSync(`${tmpdir()}\\dok-pdf-`);
const edge = spawn(EDGE, [
  "--headless=new",
  `--remote-debugging-port=${PORT}`,
  `--user-data-dir=${dataDir}`,
  "--disable-gpu", "--no-first-run", "--no-default-browser-check",
  "--hide-scrollbars",
  "about:blank",
], { stdio: "ignore" });

let exitCode = 1;
try {
  // 1) wait for devtools endpoint
  let targets = null;
  for (let i = 0; i < 40 && !targets; i++) {
    await sleep(300);
    try {
      const res = await fetch(`http://127.0.0.1:${PORT}/json`);
      const list = await res.json();
      targets = list.filter((t) => t.type === "page");
    } catch { /* not up yet */ }
  }
  if (!targets?.length) throw new Error("Edge devtools never came up");

  // 2) CDP session
  const ws = new WebSocket(targets[0].webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = () => rej(new Error("ws error")); });

  let seq = 0;
  const pending = new Map();
  const eventWaiters = [];
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
    } else if (msg.method) {
      for (const w of eventWaiters) w(msg);
    }
  };
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++seq;
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const waitForEvent = (name, timeoutMs = 20000) => new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error(`timeout waiting for ${name}`)), timeoutMs);
    const fn = (msg) => {
      if (msg.method === name) { clearTimeout(t); eventWaiters.splice(eventWaiters.indexOf(fn), 1); resolve(msg.params); }
    };
    eventWaiters.push(fn);
  });

  await send("Page.enable");

  // 3) load + print
  const url = pathToFileURL(inHtml).href;
  await send("Page.navigate", { url });
  await waitForEvent("Page.loadEventFired");
  await sleep(500); // fonts / layout settle

  const footer = `<div style="width:100%;padding:0 ${SIDE};display:flex;justify-content:space-between;align-items:center;font-family:'Segoe UI',Arial,sans-serif;font-size:7.5px;color:#7d8391;">
      <span>${footerLeft.replace(/</g, "&lt;")}</span>
      <span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span>
    </div>`;
  const res = await send("Page.printToPDF", {
    printBackground: true,
    displayHeaderFooter: true,
    headerTemplate: "<div style='width:100%;height:2px'></div>",
    footerTemplate: footer,
    ...SIZES[size],
    ...M,
    scale: 1,
  });
  writeFileSync(outPdf, Buffer.from(res.data, "base64"));
  console.log(`wrote ${outPdf} (${size}, ${Buffer.from(res.data, "base64").length} bytes)`);
  ws.close();
  exitCode = 0;
} finally {
  edge.kill();
  try { rmSync(dataDir, { recursive: true, force: true }); } catch { }
}
process.exit(exitCode);
