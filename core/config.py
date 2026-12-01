"""Runtime configuration. All settings are environment-driven (12-factor) so the
same image runs locally, on a VM, on AWS, or on GCP — only env vars differ."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DOKKAEBI_", env_file=".env", extra="ignore")

    # sqlite:///path for local dev/test; postgresql+psycopg://... for Postgres
    database_url: str = "sqlite:///./dokkaebi.db"
    api_host: str = "0.0.0.0"
    api_port: int = 8100
    mcp_host: str = "0.0.0.0"
    mcp_port: int = 8101

    # Open (passwordless) signup — DEV/TEST ONLY. Default OFF now that
    # invite-code auth exists (docs/mockups/invite-codes/README.md): the
    # canonical creation path is admin invite code + username + password.
    # tests/conftest.py pins it TRUE for the legacy token-fixture flows.
    allow_open_signup: bool = False

    # Invite-code lifetime in days from creation (DOKKAEBI_INVITE_TTL_DAYS).
    # A code dies at this window OR on first use, whichever comes first.
    invite_ttl_days: int = 7

    # Password-reset OTP lifetime in minutes from creation
    # (DOKKAEBI_OTP_TTL_MINUTES). A code dies at this window OR on first use,
    # whichever comes first (docs/mockups/admin-users/README.md).
    otp_ttl_minutes: int = 30

    # View-as session lifetime in hours (DOKKAEBI_VIEW_AS_TTL_HOURS) — the
    # read-only admin "view as" token bound to a target workspace
    # (docs/mockups/admin-users/README.md).
    view_as_ttl_hours: int = 2

    # Diffs larger than this (bytes) are truncated in Postgres; a warning flag is set.
    diff_inline_max: int = 262_144

    # Summarizer fallback chain: "provider:model,provider:model,...".
    # Providers without credentials are skipped. Template digest is the last resort,
    # so a digest always exists even fully offline.
    digest_chain: str = "openai:gpt-4o-mini,anthropic:claude-haiku-3-5,ollama:llama3.2:3b"
    llm_timeout_seconds: float = 45.0

    # Embeddings are fast calls; keep the fallback chain snappy even when a
    # provider is unreachable (local embedders should answer in milliseconds).
    embed_timeout_seconds: float = 3.0

    # Long-lived MCP connections (hosts that reuse ONE pipe across many chats,
    # e.g. LM Studio) would otherwise log a single session row for their whole
    # lifetime: the next request arriving more than this far after the previous
    # one starts a FRESH logged session instead of extending the first.
    session_split_gap_seconds: int = 600

    # P4 LLM gateway (docs/session-capture.md): pass-through OpenAI-compatible
    # proxy in front of Ollama/vLLM/any endpoint. `gateway_upstream` is the base
    # URL up to (not including) /chat/completions, e.g. http://localhost:11434/v1.
    # A per-request X-DokkaebI-Upstream header may override it for one call.
    gateway_upstream: str = ""
    # Inference can be slow; this is the upstream READ timeout (seconds), not
    # the digest-chain LLM timeout above.
    gateway_timeout_seconds: float = 600.0
    # Worker reaper: close HTTP sessions idle past this (was hardcoded in the worker).
    reaper_idle_seconds: int = 900
    worker_poll_seconds: float = 0.5

    # Token lifetime (seconds) — AGENT tokens only (Option B, minted from a
    # long-lived credential). 2026-11-29 (docs/auth-redesign-plan.md §5.6):
    # the admin-tunable `token_ttl_seconds` / `tokens_never_expire` settings
    # were removed with the rotation machinery — session + mcp tokens are
    # non-expiring by design; this env is now the sole agent-token TTL default.
    token_ttl_seconds: int = 3600
    log_level: str = "INFO"

    # Server-side skill/MD serving (docs/skill-serving-plan.md): the canonical
    # rules MD. Relative paths resolve from the repo root (the core/ package's
    # parent), so the MCP server, API, and worker all see the same file.
    skill_md_path: str = "docs/skill/dokkaebi-skill.md"
    # Hard cap on the rules MD (seed file AND saved revisions) — it lands in
    # model context, so it stays document-sized, never payload-sized.
    skill_md_max_bytes: int = 32_768
    # Hard rule (docs/skill-serving-plan.md §3, approved 2026-11-30): the AGENT
    # channel cannot job_complete a job with zero work-log events — a completed
    # job with no record defeats the observability contract. Escape hatches:
    # meta.no_log=true declared at job_create, or the human Close-job card
    # (manual=True). job_fail is exempt (the failure IS the record).
    require_log_before_complete: bool = True


settings = Settings()


def is_postgres() -> bool:
    return settings.database_url.startswith("postgresql")
