/**
 * App theme (nav-unification DEPLOY_PLAN phase 0 — decision D2: per-server).
 *
 * `dark` — the existing neutral zinc look (default; NO data-theme attribute).
 * `slate` — cool blue-gray (mockup option C; data-theme="slate" on <html>).
 * The palette (option B "ember") stays a dev-only experiment — not offered.
 *
 * The value is the per-user server setting `app_theme`
 * (core/settings.py USER_KEYS, Admin → Board & display). applyTheme() is a
 * pure DOM write so both the shell (on load) and the admin panel (on change)
 * can drive it. `?theme=dark|slate` is a NON-persistent preview.
 */
export type AppTheme = "dark" | "slate";

export function applyTheme(theme: AppTheme): void {
  if (typeof document === "undefined") return;
  const el = document.documentElement;
  if (theme === "slate") el.dataset.theme = "slate";
  else delete el.dataset.theme;
}

/** Any stored/preview value → a safe AppTheme (unknown → dark). */
export function themeFromSetting(value: unknown): AppTheme {
  return String(value ?? "dark") === "slate" ? "slate" : "dark";
}

/** `?theme=` preview — convenience for testing/screenshots; never persisted. */
export function previewTheme(): AppTheme | null {
  if (typeof window === "undefined") return null;
  const v = new URLSearchParams(window.location.search).get("theme");
  return v === "dark" || v === "slate" ? v : null;
}
