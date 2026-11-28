"""Export bionic's real board jobs into docs/mockups/job-card/shared.js."""
import json
import os
import urllib.request

BASE = "http://localhost:8100"

def req(method, path, body=None, token=None):
    r = urllib.request.Request(BASE + path, method=method)
    r.add_header("content-type", "application/json")
    if token:
        r.add_header("X-Dokkaebi-Token", token)
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(r, data=data, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))

tok = req("POST", "/api/v1/users", {"username": "bionic"})["token"]
jobs = req("GET", "/api/v1/jobs?limit=50", token=tok)["jobs"]

def slim(j):
    cc = j.get("code_change") or {}
    return {
        "id": j["id"],
        "task": j["task"],
        "status": j["status"],
        "progress": j.get("progress"),
        "repo": j.get("repo") or "",
        "branch": j.get("branch") or "",
        "user": j.get("user"),
        "agent": {"name": (j.get("agent") or {}).get("name"),
                  "provider": (j.get("agent") or {}).get("provider"),
                  "model": (j.get("agent") or {}).get("model")},
        "headline": j.get("headline"),
        "code_change": {"title": cc.get("title"), "status": cc.get("status")} if cc else None,
        "tokens_in": j.get("tokens_in") or 0,
        "tokens_out": j.get("tokens_out") or 0,
        "cost_usd": j.get("cost_usd") or 0.0,
        "created_at": str(j.get("created_at")),
        "updated_at": str(j.get("updated_at")),
        "finished_at": j.get("finished_at"),
        "work_type": j.get("work_type"),
        "fingerprint": j.get("fingerprint") or [],
        "facts": j.get("facts") or [],
        "outcome": j.get("outcome"),
        "progress_label": j.get("progress_label"),
        "handoff_count": j.get("handoff_count") or 0,
    }

out = [slim(j) for j in jobs]
payload = json.dumps(out, ensure_ascii=False, indent=1)

js = f"""/* ============================================================
   Dokkaebi · job-card mockups (phase 4 of docs/workflow-job-cards.md)
   Real board data — exported from GET /api/v1/jobs for workspace "bionic".
   Regenerate: python examples/export_card_mockup_data.py
   ============================================================ */
window.DK_EXPORTED_AT = {json.dumps(str(jobs[0]["updated_at"]) if jobs else "")};
window.DK_WORKSPACE = "bionic";
window.DK_JOBS = {payload};

// ---------- tiny render helpers shared by the variants ----------
function dkEscape(s) {{
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c]));
}}
function dkAgo(iso) {{
  if (!iso) return "";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 5) return "just now";
  if (s < 60) return Math.floor(s) + "s ago";
  if (s < 3600) return Math.floor(s/60) + "m ago";
  if (s < 86400) return Math.floor(s/3600) + "h ago";
  return Math.floor(s/86400) + "d ago";
}}
function dkNum(n) {{ return (n == null ? 0 : n).toLocaleString("en-US"); }}
"""

out_path = os.path.join(os.path.dirname(__file__), "..", "docs", "mockups", "job-card", "shared.js")
with open(out_path, "w", encoding="utf-8") as f:
    f.write(js)
print(f"exported {len(out)} jobs -> shared.js ({len(payload)} bytes of data)")
for j in out:
    print(f"  [{j['work_type']:<9}] {j['status']:<10} {j['task'][:60]}")
