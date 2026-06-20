from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, overridable via environment / .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App ---
    APP_NAME: str = "Aegis Agents"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    API_PREFIX: str = "/api/v1"

    # --- Security / JWT ---
    # NOTE: generate a strong secret in production (e.g. `openssl rand -hex 32`).
    JWT_SECRET: str = "dev-insecure-secret-change-me-please-0123456789abcdef"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    MAX_LOGIN_ATTEMPTS: int = 5
    LOCKOUT_MINUTES: int = 15

    # --- Database ---
    # Defaults to SQLite so the app runs with zero external dependencies.
    # In docker-compose this is overridden with a Postgres async URL.
    DATABASE_URL: str = "sqlite+aiosqlite:///./aegis.db"

    # --- Cache / Redis ---
    # "memory://" uses an in-process fake Redis (no server needed for dev/tests).
    REDIS_URL: str = "memory://"

    # --- Policy engine (OPA) ---
    # When unset, PolicyService falls back to a built-in evaluator (no sidecar needed).
    OPA_SIDECAR_URL: str = ""

    # --- CORS ---
    CORS_ORIGINS: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # --- LLM provider (the agent "brain") ---
    # "mock" runs a deterministic, key-free brain (dev/tests/offline demos).
    # "anthropic" / "openai" call the real APIs with the user's key.
    LLM_PROVIDER: str = "mock"
    LLM_MODEL: str = "claude-opus-4-8"
    ANTHROPIC_API_KEY: str = ""
    OPENAI_API_KEY: str = ""

    # --- Autonomous agent loop guardrails ---
    AGENT_MAX_STEPS: int = 6          # hard cap on model<->tool iterations per run
    AGENT_MAX_TOOL_CALLS: int = 12    # hard cap on total tool executions per run
    AGENT_MAX_COST_CENTS: int = 100   # hard spend ceiling per run (estimated); negative = disabled

    # --- Soul (hidden system prompt) ---
    # Local, per-user. If a sealed vault exists at SOUL_VAULT_PATH it is loaded and
    # decrypted in memory only; otherwise the public default persona is used.
    SOUL_VAULT_PATH: str = ""         # e.g. ~/.aegis/soul.vault (kept out of the repo)
    SOUL_PASSPHRASE: str = ""         # designer passphrase; empty uses the embedded key

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
