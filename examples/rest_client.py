"""Minimal REST client for Dokkaebi. Used by the demo and any custom agent bridge."""

import httpx


class DokkaebiError(RuntimeError):
    def __init__(self, status: int, body: str):
        self.status = status
        super().__init__(f"HTTP {status}: {body}")


class Dokkaebi:
    def __init__(self, base_url: str, token: str | None = None):
        self.base = base_url.rstrip("/")
        self.client = httpx.Client(
            base_url=self.base,
            headers={"X-Dokkaebi-Token": token} if token else {},
            timeout=30,
        )

    def _req(self, method: str, path: str, json: dict | None = None, params: dict | None = None) -> dict:
        r = self.client.request(method, path, json=json, params=params)
        if r.status_code >= 400:
            raise DokkaebiError(r.status_code, r.text)
        return r.json() if r.text else {}

    # users
    def create_user(self, username: str) -> dict:
        return self._req("POST", "/api/v1/users", {"username": username})

    def me(self) -> dict:
        return self._req("GET", "/api/v1/users/me")

    # agents
    def register_agent(self, name: str, provider: str = "custom", model: str = "", tags: list[str] | None = None) -> dict:
        return self._req("POST", "/api/v1/agents", {"name": name, "provider": provider, "model": model, "tags": tags or []})

    def agents(self) -> dict:
        return self._req("GET", "/api/v1/agents")

    # jobs
    def create_job(self, agent_id: str, task: str, repo: str = "", branch: str = "", base_sha: str = "",
                   project: str = "", work_type: str = "") -> dict:
        return self._req("POST", "/api/v1/jobs", {"agent_id": agent_id, "task": task, "repo": repo, "branch": branch,
                                                     "base_sha": base_sha, "project": project, "work_type": work_type})

    def jobs(self, status: str | None = None, agent_id: str | None = None, work_type: str | None = None,
             folder: str | None = None, limit: int = 50) -> dict:
        params = {"limit": limit}
        if status:
            params["status"] = status
        if agent_id:
            params["agent_id"] = agent_id
        if work_type:
            params["work_type"] = work_type
        if folder:
            params["folder"] = folder
        return self._req("GET", "/api/v1/jobs", None, params=params)

    def job(self, job_id: str, after_seq: int = 0) -> dict:
        return self._req("GET", f"/api/v1/jobs/{job_id}", None, params={"after_seq": after_seq})

    def log(self, job_id: str, text: str, type: str = "progress", data: dict | None = None) -> dict:
        return self._req("POST", f"/api/v1/jobs/{job_id}/events", {"job_id": job_id, "text": text, "type": type, "data": data or {}})

    def status(self, job_id: str, **kw) -> dict:
        return self._req("PATCH", f"/api/v1/jobs/{job_id}/status", kw)

    def handoff(self, job_id: str, context_md: str = "", diff: str = "", summary_note: str = "") -> dict:
        return self._req("POST", f"/api/v1/jobs/{job_id}/handoff", {"context_md": context_md, "diff": diff, "summary_note": summary_note})

    def complete(self, job_id: str, summary_note: str = "", diff: str = "") -> dict:
        return self._req("POST", f"/api/v1/jobs/{job_id}/complete", {"summary_note": summary_note, "diff": diff})

    def fail(self, job_id: str, reason: str = "") -> dict:
        return self._req("POST", f"/api/v1/jobs/{job_id}/fail", {"reason": reason})

    def context(self, job_id: str, last_events: int = 50) -> dict:
        return self._req("GET", f"/api/v1/jobs/{job_id}/context", None, params={"last_events": last_events})

    # in-house code review
    def propose_code(self, job_id: str, title: str, diff: str, base_sha: str = "", head_sha: str = "") -> dict:
        return self._req("POST", f"/api/v1/jobs/{job_id}/code", {"title": title, "diff": diff, "base_sha": base_sha, "head_sha": head_sha})

    # project folders (docs/project-folders.md)
    def folders(self) -> dict:
        return self._req("GET", "/api/v1/folders")

    def move_job(self, job_id: str, project: str = "") -> dict:
        return self._req("POST", f"/api/v1/jobs/{job_id}/move", {"project": project})

    def sessions(self, limit: int = 25) -> dict:
        return self._req("GET", "/api/v1/sessions", None, params={"limit": limit})

    # Admin console (docs/mockups/admin-area/README.md): connections live there now —
    # the old POST /sessions/{id}/move is retired; the rail counts jobs only.
    def admin_sessions(self, state: str = "all", client: str | None = None,
                       limit: int = 100, include_hidden: bool = False) -> dict:
        return self._req(
            "GET", "/api/v1/admin/sessions", None,
            params={"state": state, "client": client or "", "limit": limit,
                    "include_hidden": "true" if include_hidden else "false"},
        )

    def set_session_hidden(self, session_id: str, hidden: bool) -> dict:
        return self._req("PATCH", f"/api/v1/admin/sessions/{session_id}", {"hidden": hidden})

    def admin_overview(self) -> dict:
        return self._req("GET", "/api/v1/admin/overview")

    # two-tier settings — `None` value resets the key to its env default (row deleted)
    def my_settings(self, payload: dict | None = None) -> dict:
        if payload is None:
            return self._req("GET", "/api/v1/settings")
        return self._req("PUT", "/api/v1/settings", payload)

    def admin_settings(self, payload: dict | None = None) -> dict:
        if payload is None:
            return self._req("GET", "/api/v1/admin/settings")
        return self._req("PUT", "/api/v1/admin/settings", payload)  # 403 without users.is_admin

    def code_state(self, job_id: str) -> dict:
        return self._req("GET", f"/api/v1/jobs/{job_id}/code")

    def review(self, change_id: str, action: str, comment: str = "") -> dict:
        return self._req("PATCH", f"/api/v1/code/{change_id}", {"action": action, "comment": comment})

    # search
    def search(self, query: str, **params) -> dict:
        body = {"query": query, **params}
        return self._req("POST", "/api/v1/search", body)
