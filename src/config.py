"""
Central configuration for the Content Moderation Agent.
Reads all settings from environment variables (see .env.example).
"""
import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    # --- Anthropic / Claude ---
    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
    # NOTE (deviation from spec): the spec's classification_agent.py pseudocode
    # calls model="claude-sonnet-4-6", a placeholder id that does not exist.
    # We use the real current model id, overridable via CLAUDE_MODEL.
    CLAUDE_MODEL: str = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-5")

    # --- Database ---
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql://moderationuser:moderationpass@localhost:5493/moderationdb",
    )

    # --- Redis (priority queue + cache) ---
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6443/0")

    # --- Notifications ---
    # NOTE (deviation from spec): no real SMTP/Slack credentials are
    # provisioned for this POC. If SLACK_WEBHOOK_URL is set, notifications are
    # posted for real; otherwise they run in "simulated" mode (logged +
    # persisted to the DB so GET endpoints still return faithful results).
    SLACK_WEBHOOK_URL: str = os.getenv("SLACK_WEBHOOK_URL", "")
    TS_TEAM_EMAIL: str = os.getenv("TS_TEAM_EMAIL", "")

    # --- Policy engine ---
    POLICY_RULES_PATH: str = os.getenv("POLICY_RULES_PATH", "policy/policy_rules.yaml")

    # --- Repeat-offense escalation thresholds (graduated action) ---
    # See scope doc risk mitigation: "Kademeli aksiyon (uyarı->sınırlama->kaldırma)"
    REPEAT_TEMP_BAN_THRESHOLD: int = int(os.getenv("REPEAT_TEMP_BAN_THRESHOLD", "2"))
    REPEAT_PERMANENT_BAN_THRESHOLD: int = int(
        os.getenv("REPEAT_PERMANENT_BAN_THRESHOLD", "5")
    )

    # --- App ---
    APP_ENV: str = os.getenv("APP_ENV", "development")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    def safe_dict(self) -> dict:
        """Dict of settings safe to log: secrets and credential-bearing URLs
        are masked. Use instead of vars()/repr() anywhere config might end up
        in logs or API responses (see SEC-003 in the test design doc)."""

        def _mask_url(url: str) -> str:
            if not url or "://" not in url:
                return url
            scheme, rest = url.split("://", 1)
            if "@" in rest:
                _, host_part = rest.rsplit("@", 1)
                return f"{scheme}://***:***@{host_part}"
            return f"{scheme}://***"

        return {
            "ANTHROPIC_API_KEY": "***" if self.ANTHROPIC_API_KEY else "",
            "CLAUDE_MODEL": self.CLAUDE_MODEL,
            "DATABASE_URL": _mask_url(self.DATABASE_URL),
            "REDIS_URL": _mask_url(self.REDIS_URL),
            "SLACK_WEBHOOK_URL": "***" if self.SLACK_WEBHOOK_URL else "",
            "POLICY_RULES_PATH": self.POLICY_RULES_PATH,
            "APP_ENV": self.APP_ENV,
            "LOG_LEVEL": self.LOG_LEVEL,
        }


settings = Settings()
