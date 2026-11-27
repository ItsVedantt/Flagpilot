from typing import Any, Optional
from urllib.parse import urlparse
from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "FlagPilot API"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True
    PORT: int = 8080
    HOST: str = "127.0.0.1"

    # SQLite Database connection string
    DATABASE_URL: str = "sqlite:///./flagpilot.db"

    # Self-hosted Flagsmith Base API URL (port 8000 in official docker-compose.yml)
    FLAGSMITH_API_URL: str = "http://localhost:8000/api/v1"
    FLAGSMITH_TIMEOUT_SECONDS: float = 10.0

    # Client-side (or SDK) Environment Keys per environment (sent as X-Environment-Key)
    # Stored in backend .env so frontend never needs to hold raw keys.
    FLAGSMITH_DEV_KEY: Optional[str] = ""
    FLAGSMITH_STAGING_KEY: Optional[str] = ""
    FLAGSMITH_PROD_KEY: Optional[str] = ""

    # Server-side Flagsmith Management API Token (NEVER expose to frontend)
    # Organisation API Key uses "Api-Key" auth scheme; personal auth tokens use "Token".
    FLAGSMITH_API_TOKEN: Optional[str] = ""
    FLAGSMITH_MASTER_API_KEY: Optional[str] = ""
    FLAGSMITH_API_AUTH_SCHEME: str = "Api-Key"
    FLAGSMITH_PROJECT_ID: Optional[int] = None

    @field_validator("FLAGSMITH_PROJECT_ID", mode="before")
    @classmethod
    def _empty_str_to_none(cls, value: Any) -> Optional[int]:
        if value == "" or value is None:
            return None
        return int(value)

    # Optional AI Release Advisor Configuration (strictly advisory; never modifies flags)
    # Supported AI_PROVIDER: auto | gemini | openai | anthropic | openai_compatible | rule_based
    AI_PROVIDER: str = "auto"
    AI_API_KEY: Optional[str] = ""
    AI_MODEL: Optional[str] = ""
    AI_BASE_URL: Optional[str] = ""
    AI_TIMEOUT_SECONDS: float = 15.0

    @property
    def flagsmith_api_base(self) -> str:
        """Normalized Flagsmith v1 API base URL without trailing slash."""
        return self.FLAGSMITH_API_URL.strip().rstrip("/")

    @property
    def flagsmith_origin(self) -> str:
        """Root origin (scheme + netloc) of the Flagsmith server for /health checks."""
        parsed = urlparse(self.flagsmith_api_base)
        return f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else "http://localhost:8000"

    @property
    def management_api_token(self) -> str:
        """Returns configured server-side management token (prefers FLAGSMITH_API_TOKEN)."""
        token = (self.FLAGSMITH_API_TOKEN or self.FLAGSMITH_MASTER_API_KEY or "").strip()
        return token

    @property
    def ai_api_key_value(self) -> str:
        """Returns stripped AI API key from server environment without logging."""
        return (self.AI_API_KEY or "").strip()

    @property
    def ai_api_key_configured(self) -> bool:
        return bool(self.ai_api_key_value)

    @property
    def ai_base_url_configured(self) -> bool:
        return bool((self.AI_BASE_URL or "").strip())

    @property
    def configured_ai_provider(self) -> str:
        raw = (self.AI_PROVIDER or "auto").strip().lower()
        allowed = {"auto", "gemini", "openai", "anthropic", "openai_compatible", "rule_based"}
        return raw if raw in allowed else "auto"

    @property
    def resolved_ai_provider(self) -> str:
        """
        Determines the active advisor provider. Falls back to 'rule_based'
        whenever AI_PROVIDER=rule_based or no AI_API_KEY is present (unless an
        explicit local openai_compatible base URL without auth is configured? No,
        require AI_API_KEY or explicit openai_compatible + AI_BASE_URL).
        """
        configured = self.configured_ai_provider
        if configured == "rule_based":
            return "rule_based"
        if configured == "openai_compatible" and self.ai_base_url_configured:
            return "openai_compatible"
        if not self.ai_api_key_configured:
            return "rule_based"
        if configured != "auto":
            return configured

        key = self.ai_api_key_value
        if key.startswith("AIza"):
            return "gemini"
        if key.startswith("sk-ant-"):
            return "anthropic"
        if self.ai_base_url_configured:
            return "openai_compatible"
        if key.startswith("sk-"):
            return "openai"
        return "gemini"

    @property
    def resolved_ai_model(self) -> str:
        custom = (self.AI_MODEL or "").strip()
        if custom:
            return custom
        defaults = {
            "gemini": "gemini-2.5-flash",
            "openai": "gpt-4o-mini",
            "anthropic": "claude-3-5-haiku-latest",
            "openai_compatible": "gpt-4o-mini",
            "rule_based": "deterministic-rule-advisor-v1",
        }
        return defaults.get(self.resolved_ai_provider, "deterministic-rule-advisor-v1")

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
