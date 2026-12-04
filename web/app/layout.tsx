import "./globals.css";
import "./tokens.css"; // theme tokens — dark (default) · slate (D2 per-server setting)
import { AppShell } from "../components/AppShell";

export const metadata = {
  title: "Dokkaebi — Agentic Work Observatory",
  description: "Agent work across Claude, OpenAI, and open-source models — at a glance and in detail.",
};

export default function Root({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      {/* AppShell keeps the folder rail on every page (board + job detail). */}
      <body className="min-h-screen antialiased">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
