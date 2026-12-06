"use client";

import { useEffect, useState } from "react";
import { token } from "../../lib/api";
import { Login } from "../../components/board/Login";
import { Harness } from "../../components/harness/Harness";

/**
 * /harness — the in-product AI harness (Phase 3, docs/ai-harness-plan.md).
 * A standalone surface (like /admin and /sql): no folder/containers sidebar —
 * the chat rail carries its own projects group — so the SurfaceBar spans from
 * the AppRail (Board · Harness · Reports) to the window edge. The 64px rail
 * stays (the Harness nav entry lives between Board and Reports).
 */
export default function HarnessPage() {
  // Hydration-safe: the server + first client paint return null (AppShell
  // shows the shared placeholder); the login/app branch only after mount.
  const [clientAuth, setClientAuth] = useState(false);
  useEffect(() => setClientAuth(true), []);
  if (!clientAuth) return null;
  if (!token()) return <Login />;
  return <Harness />;
}
