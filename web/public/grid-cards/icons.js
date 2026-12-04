/* ============================================================
   Dokkaebi nav-unification mockups — inline icon set.
   Lucide geometry (24×24, stroke 1.75, round caps), injected into
   any element carrying [data-icon]. Real icons — no emoji.
   Static use:   <span class="ic ic-16" data-icon="board"></span>
   Dynamic use:  document.createElement → set innerHTML of dokIcon(name)
   ============================================================ */
(function () {
  const P = {
    board: ['<rect x="3" y="3" width="18" height="18" rx="2"/>', '<path d="M9 3v18"/>', '<path d="M15 3v18"/>'],
    grid: ['<rect x="3" y="3" width="7" height="7" rx="1.5"/>', '<rect x="14" y="3" width="7" height="7" rx="1.5"/>', '<rect x="3" y="14" width="7" height="7" rx="1.5"/>', '<rect x="14" y="14" width="7" height="7" rx="1.5"/>'],
    reports: ['<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/>', '<path d="M14 2v4a2 2 0 0 0 2 2h4"/>', '<path d="M10 9H8"/>', '<path d="M16 13H8"/>', '<path d="M16 17H8"/>'],
    admin: ['<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/>', '<circle cx="12" cy="12" r="3"/>'],
    mcp: ['<path d="M12 22v-4"/>', '<path d="M8 10V3"/>', '<path d="M16 10V3"/>', '<path d="M5 10h14v2a7 7 0 0 1-7 7 7 7 0 0 1-7-7Z"/>'],
    user: ['<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/>', '<circle cx="12" cy="7" r="4"/>'],
    logout: ['<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/>', '<path d="m16 17 5-5-5-5"/>', '<path d="M21 12H9"/>'],
    search: ['<circle cx="11" cy="11" r="8"/>', '<path d="m21 21-4.3-4.3"/>'],
    plus: ['<path d="M12 5v14"/>', '<path d="M5 12h14"/>'],
    chevron: ['<path d="m9 18 6-6-6-6"/>'],
    x: ['<path d="M18 6 6 18"/>', '<path d="m6 6 12 12"/>'],
    check: ['<path d="M20 6 9 17l-5-5"/>'],
    copy: ['<rect x="8" y="8" width="14" height="14" rx="2"/>', '<path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>'],
    external: ['<path d="M15 3h6v6"/>', '<path d="M10 14 21 3"/>', '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>'],
    activity: ['<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>'],
    wifi: ['<path d="M5 13a10 10 0 0 1 14 0"/>', '<path d="M8.5 16.5a5 5 0 0 1 7 0"/>', '<path d="M2 8.82a15 15 0 0 1 20 0"/>', '<circle cx="12" cy="20" r="0.8" fill="currentColor" stroke="none"/>'],
    folder: ['<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>'],
    layers: ['<path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/>', '<path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/>', '<path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>'],
    clock: ['<circle cx="12" cy="12" r="10"/>', '<path d="M12 6v6l4 2"/>'],
    sparkles: ['<path d="M9.94 15.5a2 2 0 0 0-1.44-1.44l-6.13-1.58a.5.5 0 0 1 0-.96l6.13-1.58A2 2 0 0 0 9.94 8.5l1.58-6.13a.5.5 0 0 1 .96 0l1.58 6.13a2 2 0 0 0 1.44 1.44l6.13 1.58a.5.5 0 0 1 0 .96l-6.13 1.58a2 2 0 0 0-1.44 1.44l-1.58 6.13a.5.5 0 0 1-.96 0Z"/>', '<path d="M20 3v4"/>', '<path d="M22 5h-4"/>', '<path d="M4 17v2"/>', '<path d="M5 18H3"/>'],
    command: ['<path d="M15 6v12a3 3 0 1 0 3-3H6a3 3 0 1 0 3 3V6a3 3 0 1 0-3 3h12a3 3 0 1 0-3-3"/>'],
    more: ['<circle cx="12" cy="12" r="0.9" fill="currentColor" stroke="none"/>', '<circle cx="19" cy="12" r="0.9" fill="currentColor" stroke="none"/>', '<circle cx="5" cy="12" r="0.9" fill="currentColor" stroke="none"/>'],
    shield: ['<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>'],
    key: ['<path d="m21 2-2 2"/>', '<path d="m13.4 10.6 7.6-7.6"/>', '<path d="M15.5 7.5 19 4"/>', '<path d="M11.61 12.39A5.5 5.5 0 1 1 3.83 4.61a5.5 5.5 0 0 1 7.78 7.78Z"/>', '<path d="m12 13-9 9"/>', '<path d="M16 16h.01"/>'],
    mail: ['<rect x="2" y="4" width="20" height="16" rx="2"/>', '<path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>'],
    users: ['<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/>', '<circle cx="9" cy="7" r="4"/>', '<path d="M22 21v-2a4 4 0 0 0-3-3.87"/>', '<path d="M16 3.13a4 4 0 0 1 0 7.75"/>'],
    lock: ['<rect x="3" y="11" width="18" height="11" rx="2"/>', '<path d="M7 11V7a5 5 0 0 1 10 0v4"/>'],
    arrowr: ['<path d="M5 12h14"/>', '<path d="m12 5 7 7-7 7"/>'],
    arrowl: ['<path d="M19 12H5"/>', '<path d="m12 19-7-7 7-7"/>'],
    refresh: ['<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/>', '<path d="M21 3v5h-5"/>'],
    pin: ['<path d="M12 17v5"/>', '<path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1z"/>'],
    move: ['<polyline points="5 9 2 12 5 15"/>', '<polyline points="9 5 12 2 15 5"/>', '<polyline points="15 19 12 22 9 19"/>', '<polyline points="19 9 22 12 19 15"/>', '<line x1="2" y1="12" x2="22" y2="12"/>', '<line x1="12" y1="2" x2="12" y2="22"/>'],
    inbox: ['<path d="M22 12h-6l-2 3h-4l-2-3H2"/>', '<path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>'],
    database: ['<ellipse cx="12" cy="5" rx="9" ry="3"/>', '<path d="M3 5v14a9 3 0 0 0 18 0V5"/>', '<path d="M3 12a9 3 0 0 0 18 0"/>'],
    zap: ['<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>'],
    kanban: ['<rect x="3" y="3" width="18" height="18" rx="2"/>', '<path d="M8 7v7"/>', '<path d="M12 7v4"/>', '<path d="M16 7v9"/>'],
    sliders: ['<path d="M4 21v-7"/>', '<path d="M4 10V3"/>', '<path d="M12 21v-9"/>', '<path d="M12 8V3"/>', '<path d="M20 21v-5"/>', '<path d="M20 12V3"/>', '<path d="M2 14h4"/>', '<path d="M10 8h4"/>', '<path d="M18 16h4"/>'],
  };

  window.dokIcon = function (name) {
    const parts = P[name] || P.more;
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + parts.join("") + "</svg>";
  };

  function inject(root) {
    (root || document).querySelectorAll("[data-icon]").forEach(function (el) {
      if (el.dataset.iconDone) return;
      el.dataset.iconDone = "1";
      el.innerHTML = window.dokIcon(el.dataset.icon);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { inject(document); });
  } else {
    inject(document);
  }
  window.dokInjectIcons = inject; // for dynamically added views
})();
