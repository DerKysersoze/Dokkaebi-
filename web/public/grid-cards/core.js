/* ============================================================
   grid-cards — the approved nav-unification grid surface engine (live)
   (docs/mockups/nav-unification/DEPLOY_PLAN.md, phase 2, decision D1)

   Ported from docs/mockups/nav-unification/render.js (D.mountGrid + helpers
   + move menu), approved as the mockup app-rail v3 grid. Differences from
   the mockup — live is live:
     - mutations route through window.GridBridge (the React shell,
       web/components/grid/GridCardsShell.tsx): openJob / openProject /
       moveJob(id, projectName|"") / createProject(name, goal) / refresh().
       The mockup's in-memory fallbacks are gone.
     - the Move-to… menu is the SHARED React component (D5, phase 4):
       web/components/move/MoveMenu.tsx — the move button calls
       GridBridge.openMoveMenu(id6, anchorRect); the shell renders it.
     - "New project" needs a GOAL (server rule: kind=project requires one).
     - pins + groups persist per browser (localStorage), not per page load.
     - chips / virtualized preview experiments dropped (not in the approved
       mix: sections + collapsible mutuals + groups cycle + pins + A–Z).

   Self-contained: no framework, no external deps.
   window.GridCards:
     init(cfg)            cfg: { root: HTMLElement, seed }
     setDataset(seed)     re-render with new data (board/pins/groups survive)
     flashProject(name)   search + scroll + flash a bucket ("Shared to → card")
     state                the current engine state (debug/verification)

   Seed shape (built by the shell):
     { rollups: { projects_active, projects_delivered, projects_archived,
                  jobs_unsorted },
       projects: [{ id, name, kind, archived, delivered, job_count,
                    last_activity }],
       jobs:     [{ id6, task, status, work_type, updated_at, project }] }
   CSS: /grid-cards/core.css (scoped under #gcroot). Icons: /grid-cards/icons.js.
   ============================================================ */
(function () {
  "use strict";
  if (window.GridCards) return; // already loaded (returned to this surface)

  /* ── helpers ─────────────────────────────────────────────────── */
  const esc = (s) =>
    String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]),
    );
  const ico = (n, size) => '<span class="gc-ic gc-ic-' + (size || 14) + '" data-icon="' + n + '"></span>';
  const inject = (root) => { if (window.dokInjectIcons) window.dokInjectIcons(root || document); };

  function ago(iso) {
    if (!iso) return "—";
    let t = new Date(String(iso));
    if (isNaN(t.getTime())) t = new Date(String(iso).replace(" ", "T"));
    if (isNaN(t.getTime())) return String(iso).slice(0, 10);
    const s = Math.max(0, (Date.now() - t.getTime()) / 1000);
    if (s < 90) return "just now";
    if (s < 3600) return Math.floor(s / 60) + " min ago";
    if (s < 86400) return Math.floor(s / 3600) + " h ago";
    if (s < 7 * 86400) return Math.floor(s / 86400) + " d ago";
    return t.toLocaleDateString();
  }

  const DOT = { active: "em", completed: "em", handoff: "sky", failed: "rose", paused: "amber" };
  const dotCls = (st) => "gc-dot " + (DOT[st] || "t4");

  /* ── persisted preferences (per browser, like the other surface prefs) ── */
  const PINS_KEY = "dokkaebi_grid_pins";
  const GROUPS_KEY = "dokkaebi_grid_groups";
  function loadPins() {
    try {
      const v = JSON.parse(window.localStorage.getItem(PINS_KEY) || "[]");
      return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
    } catch (e) { return []; }
  }
  const savePins = (a) => { try { window.localStorage.setItem(PINS_KEY, JSON.stringify(a)); } catch (e) {} };
  function loadGroups() {
    try {
      const v = window.localStorage.getItem(GROUPS_KEY);
      return v === "az" || v === "off" || v === "activity" ? v : "activity";
    } catch (e) { return "activity"; }
  }
  const saveGroups = (v) => { try { window.localStorage.setItem(GROUPS_KEY, v); } catch (e) {} };

  /* ── engine state ── */
  const S = {
    root: null,
    seed: null,
    board: "active",          // active | delivered | archived
    q: "",                    // search
    groups: loadGroups(),     // activity | az | off  (nav-bar cycle control)
    pins: loadPins(),         // pinned project names (top strip, top-2 preview)
    collapsed: new Set(),     // collapsed section/group labels (survive re-seeds)
  };
  const BRIDGE = () => window.GridBridge || null;
  const canWrite = () => { const b = BRIDGE(); return !!(b && !b.readOnly); };

  /* ── toasts (action feedback — the visible "it happened") ── */
  function toast(msg, icon, undoFn) {
    let root = document.getElementById("gc-toast-root");
    if (!root) { root = document.createElement("div"); root.id = "gc-toast-root"; document.body.appendChild(root); }
    const t = document.createElement("div");
    t.className = "gc-toast";
    t.innerHTML = (icon ? ico(icon, 15) : "") + "<span>" + esc(msg) + "</span>";
    if (undoFn) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "gc-undo";
      b.textContent = "Undo";
      b.addEventListener("click", () => { undoFn(); t.remove(); });
      t.appendChild(b);
    }
    root.appendChild(t);
    inject(root);
    setTimeout(() => { t.classList.add("gc-out"); setTimeout(() => t.remove(), 320); }, undoFn ? 6500 : 2800);
  }

  /* ── data access ── */
  const projJobs = (name) => (S.seed.jobs || []).filter((j) => j.project === name);
  const unsortedJobs = () => (S.seed.jobs || []).filter((j) => !j.project);
  const byName = (a, b) => a.name.localeCompare(b.name);
  const lastActivity = (p) => {
    let m = "";
    projJobs(p.name).forEach((j) => { const u = String(j.updated_at || ""); if (u > m) m = u; });
    return m || String(p.last_activity || "");
  };

  /* ── move cards — shared React menu (D5, phase 4) ─────────────
     The small move button (minicards + the incoming dock) is the only engine
     part left: it asks the shell to render the SHARED menu —
     web/components/move/MoveMenu.tsx. One menu, one toast, one Undo, on every
     card surface (grid minicards · dock · board job cards). The former vanilla
     popover lived here and was retired in phase 4 (DEPLOY_PLAN D5):
     destinations (mutuals ⇌ first · Unsorted tray · create+goal) and the
     Undo toast now live in the React component; mutations still flow through
     GridBridge.moveJob / createProject / refresh (real API + shell refresh). */
  function requestMoveMenu(el, id6) {
    const b = BRIDGE();
    if (!b || typeof b.openMoveMenu !== "function") { toast("move menu unavailable — reload the grid surface", "x"); return; }
    const r = el.getBoundingClientRect ? el.getBoundingClientRect() : { left: 0, right: 0, top: 0, bottom: 0 };
    b.openMoveMenu(id6, r);
  }


  /* ── card + bucket rendering ── */
  function minicard(j) {
    return (
      '<div class="gc-minicard" data-gcjid="' + esc(j.id6) + '" title="Open job #' + esc(j.id6) + '">' +
        '<div class="t"><span class="' + dotCls(j.status) + '"></span><span>' + esc(j.task) + "</span></div>" +
        '<div class="m"><span class="lbl">' + esc(j.work_type || "—") + "</span><span>" + ago(j.updated_at) + "</span>" +
        (canWrite()
          ? '<button type="button" class="gc-movebtn" data-gcmove="' + esc(j.id6) + '" title="Move this job — to a project, a mutual swarm, or back to unsorted">' + ico("move", 14) + "</button>"
          : "") +
        "</div></div>"
    );
  }

  /* shared-with pips — the owner (ringed) + up to 3 members + "+N"; the
     tooltip lists everyone. Owner-only projects show the single owner pip
     (conveys "not shared"). Data: the seed's members (owner + granted). */
  function sharedPips(members) {
    if (!members || !members.length) return "";
    const owner = members.find((m) => m.role === "owner") || members[0];
    const others = members.filter((m) => m !== owner);
    const CAP = 3;
    const shown = others.slice(0, CAP);
    const extra = others.length - shown.length;
    const ini = (u) => (String(u).trim().charAt(0) || "?").toUpperCase();
    const title = "Owner: " + owner.username +
      (others.length ? " · Shared with: " + others.map((m) => m.username).join(", ") : " · not shared");
    let html = '<span class="gc-pips" title="' + esc(title) + '">';
    html += '<span class="gc-pip owner">' + esc(ini(owner.username)) + "</span>";
    for (const m of shown) html += '<span class="gc-pip">' + esc(ini(m.username)) + "</span>";
    if (extra > 0) html += '<span class="gc-pip more">+' + extra + "</span>";
    return html + "</span>";
  }

  function bucket(p) {
    const isMut = p.kind === "mutual";
    const isPinned = S.pins.includes(p.name);
    let js = projJobs(p.name).sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")));
    if (isPinned) {
      // pinned buckets: compact 2-card preview — running (agent active) first, then most recent
      js = js.slice().sort(
        (a, b) => (Number(b.status === "active") - Number(a.status === "active")) ||
          String(b.updated_at || "").localeCompare(String(a.updated_at || "")),
      );
    }
    const CAP = isMut || isPinned ? 2 : 6; // mutuals + pinned: 2 (spec); projects: 6
    const cards = js.slice(0, CAP).map(minicard).join("");
    const tail = js.length > CAP
      ? '<div class="gc-tiny gc-muted" style="padding: 7px 4px 2px; cursor: default">+ ' + (js.length - CAP) + " more — open the project for all</div>"
      : (!js.length ? '<div class="gc-tiny gc-muted" style="padding: 6px 2px; cursor: default">no work yet</div>' : "");
    const pinBtn =
      '<button type="button" class="gc-pinbtn' + (isPinned ? " on" : "") + '" data-gcpin="' + esc(p.name) + '" title="' +
      (isPinned ? "Unpin from the top" : "Pin to the top of the grid") + '">' + ico("pin", 14) + "</button>";
    // project lifecycle actions (deliver / archive / restore) — projects only;
    // the menu is the shared React ProjectMenu via GridBridge (D5 pattern).
    const moreBtn =
      !isMut && canWrite()
        ? '<button type="button" class="gc-morebtn" data-gcprojmenu="' + esc(p.name) + '" title="Project actions — deliver, archive, restore">' + ico("more", 14) + "</button>"
        : "";
    return (
      '<div class="gc-bucket' + (isMut ? " mut" : "") + '" data-gcname="' + esc(String(p.name).toLowerCase()) + '">' +
        '<div class="gc-bhead" data-gcpname="' + esc(p.name) + '" title="' +
        (isMut ? "Mutual swarm — shared job bucket, no goal (by design). " : "") + "Open this project’s details" + '">' +
          ico(isMut ? "layers" : "folder") +
          '<span class="gc-pname">' + esc(p.name) + "</span>" +
          (isMut ? '<span class="gc-badge violet">mutual</span>' : "") +
          '<span class="gc-cnt">' + js.length + " job" + (js.length === 1 ? "" : "s") + "</span>" +
          sharedPips(p.members) +
          '<span class="gc-grow"></span>' + moreBtn + pinBtn +
          '<span class="gc-chip">' + (isPinned ? "top 2" : "updated first") + "</span>" +
        "</div>" +
        '<div class="gc-bgrid">' + cards + "</div>" + tail +
      "</div>"
    );
  }

  /* section strips + collapsible groups */
  const isCollapsed = (label) => S.collapsed.has(label);
  function strip(label, icon, badge, projs, extraCls) {
    const closed = isCollapsed(label);
    return (
      '<div class="gc-strip' + (extraCls ? " " + extraCls : "") + '">' +
        '<div class="gc-striphdr' + (closed ? " closed" : "") + '" data-gccoll="' + esc(label) + '" title="Collapse / expand ' + esc(label) + '">' +
          '<span class="chev">' + ico("chevron", 14) + "</span>" +
          ico(icon) +
          '<span class="gc-slabel">' + esc(label) + "</span>" +
          (badge || "") +
          '<span class="gc-cnt">' + projs.length + "</span>" +
        "</div>" +
        '<div class="gc-row gc-rowbody' + (closed ? " gc-hidden" : "") + '">' + projs.map(bucket).join("") + "</div>" +
      "</div>"
    );
  }
  function group(label, projs) {
    const closed = isCollapsed(label);
    return (
      '<div class="gc-group">' +
        '<div class="gc-grouphdr' + (closed ? " closed" : "") + '" data-gccoll="' + esc(label) + '" role="button" tabindex="0" title="Collapse / expand this group">' +
          '<span class="chev">' + ico("chevron", 14) + "</span>" +
          '<span class="gc-glabel">' + esc(label) + "</span>" +
          '<span class="gc-cnt">' + projs.length + "</span>" +
        "</div>" +
        '<div class="gc-groupbody' + (closed ? " gc-hidden" : "") + '"><div class="gc-row">' + projs.map(bucket).join("") + "</div></div>" +
      "</div>"
    );
  }

  function projectGroups(projs) {
    if (!projs.length) return "";
    let keys;
    if (S.groups === "az") {
      const set = new Map();
      projs.forEach((p) => {
        const c = String(p.name).trim().charAt(0).toLowerCase();
        const k = /[a-z]/.test(c) ? c : "#";
        set.set(k, [...(set.get(k) || []), p]);
      });
      keys = Array.from(set.keys()).sort((a, b) => (a === "#" ? 1 : b === "#" ? -1 : a.localeCompare(b)));
      return keys.map((k) => group(k === "#" ? "#" : k.toUpperCase(), set.get(k))).join("");
    }
    // activity — This week · Last month · Older · No work yet
    const set = new Map();
    projs.forEach((p) => {
      const t = lastActivity(p);
      const ms = t ? new Date(t.includes("T") ? t : t.replace(" ", "T")).getTime() : 0;
      let k;
      if (ms && Date.now() - ms <= 7 * 86400000) k = "This week";
      else if (ms && Date.now() - ms <= 30 * 86400000) k = "Last month";
      else if (ms) k = "Older";
      else k = "No work yet";
      set.set(k, [...(set.get(k) || []), p]);
    });
    const ORDER = ["This week", "Last month", "Older", "No work yet"];
    return ORDER.filter((k) => set.has(k)).map((k) => group(k, set.get(k))).join("");
  }

  /* ── A–Z rail ── */
  function azrail(flat) {
    const seen = new Set();
    const letters = [];
    flat.forEach((p) => {
      const c = String(p.name).trim().charAt(0).toLowerCase();
      const key = /[a-z]/.test(c) ? c : "#";
      if (!seen.has(key)) { seen.add(key); letters.push(key); }
    });
    letters.sort((a, b) => (a === "#" ? 1 : b === "#" ? -1 : a.localeCompare(b)));
    if (!letters.length) return "";
    return (
      '<nav class="gc-azrail" aria-label="Jump to letter">' +
      letters.map((l) => '<button type="button" class="gc-azb" data-gcaz="' + l + '" title="Jump to ' + (l === "#" ? "non-letter names" : l.toUpperCase()) + '">' + l.toUpperCase() + "</button>").join("") +
      "</nav>"
    );
  }

  /* A–Z jump — anchor on the section title, land just below it (the canvas is
     the scroller; the pinned bars live outside it, so no big offset is needed) */
  function azAnchor(bucketEl) {
    let holder = bucketEl.parentElement;
    for (let i = 0; holder && i < 3; i++) {
      const hdr = holder.firstElementChild;
      if (hdr && hdr.classList && (hdr.classList.contains("gc-grouphdr") || hdr.classList.contains("gc-striphdr"))) return hdr;
      holder = holder.parentElement;
    }
    return bucketEl;
  }
  function azJump(letter) {
    const canvas = S.root.querySelector("[data-gccanvas]");
    const target = canvas && canvas.querySelector('[data-gcname^="' + letter + '"]');
    if (!canvas || !target) { toast("no project starts with “" + letter.toUpperCase() + "”", "search"); return; }
    const anchor = azAnchor(target);
    const aTop = anchor.getBoundingClientRect().top;
    const cTop = canvas.getBoundingClientRect().top;
    canvas.scrollTo({ top: Math.max(0, canvas.scrollTop + (aTop - cTop) - 14), behavior: "smooth" });
  }

  /* ── the stage (dock + canvas + A–Z) ── */
  function drawStage() {
    const stage = S.root.querySelector("[data-gcstage]");
    if (!stage) return;
    let ps = (S.seed.projects || []).filter((p) =>
      S.board === "active" ? !p.archived && !p.delivered : S.board === "delivered" ? !!p.delivered : !!p.archived,
    );
    if (S.q) {
      const ql = S.q.toLowerCase();
      ps = ps.filter((p) => p.name.toLowerCase().includes(ql) || projJobs(p.name).some((j) => (j.task || "").toLowerCase().includes(ql)));
    }
    let muts = ps.filter((p) => p.kind === "mutual").sort(byName);
    let projs = ps.filter((p) => p.kind !== "mutual").sort(byName);
    let pinned = S.pins.map((nm) => ps.find((p) => p.name === nm)).filter(Boolean);
    const pset = new Set(pinned.map((p) => p.name));
    muts = muts.filter((p) => !pset.has(p.name));
    projs = projs.filter((p) => !pset.has(p.name));
    const flat = pinned.concat(muts, projs);

    let canvasHtml = "";
    if (pinned.length) canvasHtml += strip("Pinned", "pin", "", pinned, "gc-favstrip");
    if (muts.length) canvasHtml += strip("Mutual swarms", "layers", '<span class="gc-badge violet">shared bucket</span>', muts);
    if (projs.length) {
      if (S.groups === "off") canvasHtml += strip("Projects", "folder", "", projs);
      else canvasHtml += projectGroups(projs);
    }
    if (!pinned.length && !muts.length && !projs.length) {
      canvasHtml = '<div class="gc-tiny gc-muted" style="padding: 14px 4px; cursor: default">no ' + (S.board === "active" ? "active" : S.board) + ' projects' + (S.q ? ' match “' + esc(S.q) + '”' : "") + "</div>";
    }

    const unsorted = unsortedJobs().sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")));
    const UCAP = 10;
    stage.innerHTML =
      '<aside class="gc-dock" aria-label="Incoming, unsorted">' +
        '<div class="gc-dhead">' + ico("inbox", 14) + '<span class="gc-dlabel">Incoming</span><span class="gc-cnt">' + unsorted.length + "</span></div>" +
        '<div class="gc-dlist">' +
          unsorted.slice(0, UCAP).map(minicard).join("") +
          (unsorted.length > UCAP ? '<div class="gc-tiny gc-muted" style="padding: 2px 4px 2px; cursor: default">+ ' + (unsorted.length - UCAP) + " more in the tray</div>" : "") +
        "</div>" +
      "</aside>" +
      '<div class="gc-canvas" aria-label="Board canvas" data-gccanvas>' + canvasHtml + "</div>" +
      azrail(flat);
    inject(S.root);
  }

  /* ── data toolbar (board switcher · search · groups cycle · new project) ── */
  function drawDatabar() {
    if (!S.root) return;
    const R = S.seed.rollups || {};
    const seg = S.root.querySelector('[data-gcseg="boards"]');
    if (seg) {
      seg.querySelectorAll("button").forEach((b) => {
        b.classList.toggle("on", b.dataset.gcb === S.board);
        const cnt = b.querySelector(".gc-cnt");
        if (cnt) cnt.textContent = String(R["projects_" + b.dataset.gcb] || 0);
      });
    }
    const gl = S.root.querySelector("[data-gcgroupslabel]");
    if (gl) gl.textContent = "grouping: " + (S.groups === "az" ? "A–Z" : S.groups);
    const si = S.root.querySelector("[data-gcsearch]");
    if (si) si.value = S.q;
  }

  function drawAll() { drawDatabar(); drawStage(); }

  /* ── new project (name + goal — the server requires a goal) ── */
  function newProjectFormOpen() { return !S.root.querySelector("[data-gcnewpform]").classList.contains("gc-hidden"); }
  function closeNewP() {
    const btn = S.root.querySelector("[data-gcnewp]");
    const form = S.root.querySelector("[data-gcnewpform]");
    if (btn) btn.classList.remove("gc-hidden");
    if (form) form.classList.add("gc-hidden");
  }
  async function createProject() {
    const b = BRIDGE();
    if (!b) return;
    const name = S.root.querySelector("[data-gcnpname]").value.trim();
    const goal = S.root.querySelector("[data-gcnpgoal]").value.trim();
    if (!name) { toast("give the project a name first", "x"); return; }
    if (!goal) { toast("a project needs a goal — the endstate it must reach", "x"); return; }
    const go = S.root.querySelector("[data-gcnpgo]");
    go.disabled = true;
    try {
      await b.createProject(name, goal);
      if (b.refresh) await b.refresh();
      S.board = "active";
      S.q = "";
      closeNewP();
      drawAll();
      toast("created “" + name + "”", "folder");
    } catch (e) {
      toast("create failed: " + (e && e.message ? e.message : e), "x");
    } finally {
      go.disabled = false;
    }
  }

  /* ── event wiring (once per init) ── */
  function onRootClick(e) {
    const el = S.root;
    const t = (sel) => e.target.closest(sel);
    if (t("[data-gcpin]")) {
      e.stopPropagation();
      const nm = t("[data-gcpin]").dataset.gcpin;
      const i = S.pins.indexOf(nm);
      if (i >= 0) S.pins.splice(i, 1);
      else S.pins.push(nm);
      savePins(S.pins);
      toast((i >= 0 ? "unpinned “" : "pinned “") + nm + "”", "pin");
      drawStage();
      return;
    }
    if (t('[data-gcseg="boards"] button')) {
      S.board = t('[data-gcseg="boards"] button').dataset.gcb;
      drawAll();
      return;
    }
    if (t("[data-gcgroups]")) {
      S.groups = S.groups === "activity" ? "az" : S.groups === "az" ? "off" : "activity";
      saveGroups(S.groups);
      toast("grouping: " + (S.groups === "az" ? "A–Z" : S.groups), "kanban");
      drawAll();
      return;
    }
    if (t("[data-gcnewp]")) {
      t("[data-gcnewp]").classList.add("gc-hidden");
      el.querySelector("[data-gcnewpform]").classList.remove("gc-hidden");
      const inp = el.querySelector("[data-gcnpname]");
      inp.value = "";
      el.querySelector("[data-gcnpgoal]").value = "";
      setTimeout(() => inp.focus(), 0);
      return;
    }
    if (t("[data-gcnpgo]")) { createProject(); return; }
    if (t("[data-gcnpcancel]")) { closeNewP(); return; }
    if (t("[data-gccoll]")) {
      const label = t("[data-gccoll]").dataset.gccoll;
      const hdr = t("[data-gccoll]");
      const body = hdr.parentElement.querySelector(".gc-rowbody, .gc-groupbody");
      if (body) {
        const hide = !body.classList.contains("gc-hidden");
        body.classList.toggle("gc-hidden", hide);
        hdr.classList.toggle("closed", hide);
        if (hide) S.collapsed.add(label);
        else S.collapsed.delete(label);
      }
      return;
    }
    if (t("[data-gcaz]")) { azJump(t("[data-gcaz]").dataset.gcaz); return; }
    const pm = t("[data-gcprojmenu]");
    if (pm) {
      const b = BRIDGE();
      if (b && b.openProjectMenu) b.openProjectMenu(pm.dataset.gcprojmenu, pm.getBoundingClientRect());
      return;
    }
    if (t("[data-gcmove]")) { e.preventDefault(); requestMoveMenu(t("[data-gcmove]"), t("[data-gcmove]").dataset.gcmove); return; }
    const nj = t("[data-gcjid]");
    if (nj) { const b = BRIDGE(); if (b && b.openJob) b.openJob(nj.dataset.gcjid); return; }
    const np = t("[data-gcpname]");
    if (np) { const b = BRIDGE(); if (b && b.openProject) b.openProject(np.dataset.gcpname); return; }
  }

  /* ── engine API ── */
  function init(cfg) {
    S.root = cfg.root;
    S.seed = cfg.seed || { rollups: {}, projects: [], jobs: [] };
    S.root.innerHTML =
      '<div class="gc-databar">' +
        '<div class="gc-seg" data-gcseg="boards">' +
          '<button data-gcb="active" type="button">Active <span class="gc-cnt">0</span></button>' +
          '<button data-gcb="delivered" type="button">Delivered <span class="gc-cnt">0</span></button>' +
          '<button data-gcb="archived" type="button">Archived <span class="gc-cnt">0</span></button>' +
        "</div>" +
        '<span class="gc-search">' + ico("search", 14) + '<input data-gcsearch placeholder="Search projects and jobs…" aria-label="Search" autocomplete="off"></span>' +
        '<button class="gc-btn" data-gcgroups type="button" title="Cycle how projects group: activity → A–Z → off">' + ico("sliders", 14) + '<span data-gcgroupslabel>grouping: activity</span></button>' +
        '<span class="gc-grow"></span>' +
        '<button class="gc-btn gc-btn-primary" data-gcnewp type="button">' + ico("plus", 14) + "New project</button>" +
        '<span data-gcnewpform class="gc-np gc-hidden">' +
          '<input data-gcnpname name="npname" placeholder="project name" autocomplete="off">' +
          '<input data-gcnpgoal name="npgoal" placeholder="goal — the endstate it must reach" autocomplete="off">' +
          '<button class="gc-btn gc-btn-primary" data-gcnpgo type="button">Create</button>' +
          '<button class="gc-btn" data-gcnpcancel type="button" title="Cancel">' + ico("x", 14) + "</button>" +
        "</span>" +
      "</div>" +
      '<div class="gc-stage" data-gcstage></div>';
    inject(S.root);
    S.root.addEventListener("click", onRootClick);
    S.root.addEventListener("input", (e) => {
      if (e.target.matches("[data-gcsearch]")) {
        S.q = e.target.value.trim();
        drawStage();
      }
    });
    S.root.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && e.target.matches("[data-gcnpname], [data-gcnpgoal]")) { e.preventDefault(); createProject(); return; }
      if (e.key === "Escape" && newProjectFormOpen()) { closeNewP(); return; }
      if (e.key === "Enter" || e.key === " ") {
        const g = e.target.closest && e.target.closest("[data-gccoll][role=button]");
        if (g) { e.preventDefault(); g.click(); }
      }
    });
    drawAll();
  }

  function setDataset(seed) {
    S.seed = seed || { rollups: {}, projects: [], jobs: [] };
    drawAll();
  }

  /* "Shared to → card" jump: search the bucket, scroll it into the canvas
     viewport, flash it, then restore the full grid */
  function flashProject(name) {
    if (!S.root) return;
    const si = S.root.querySelector("[data-gcsearch]");
    S.q = String(name);
    if (si) si.value = S.q;
    drawStage();
    setTimeout(() => {
      const canvas = S.root.querySelector("[data-gccanvas]");
      const b = canvas && canvas.querySelector('[data-gcname="' + String(name).toLowerCase() + '"]');
      if (b && canvas) {
        canvas.scrollTo({ top: Math.max(0, b.offsetTop - 24), behavior: "smooth" });
        b.classList.add("gc-flash");
        setTimeout(() => b.classList.remove("gc-flash"), 2400);
      }
      toast("project card — “" + name + "”", "folder");
      setTimeout(() => { S.q = ""; if (si) si.value = ""; drawStage(); }, 2600);
    }, 80);
  }

  window.GridCards = {
    init,
    setDataset,
    flashProject,
    toast,
    get state() { return S; },
  };
})();
