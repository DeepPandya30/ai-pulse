"""Application settings, loaded from environment variables (never hardcoded)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    APP_ENV: Literal["development", "test", "production"] = "development"
    SECRET_KEY: str = "dev-insecure-change-me"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7

    # Any Postgres URL: postgresql+asyncpg://… or a provider URL such as Neon's postgresql://…?sslmode=require.
    DATABASE_URL: str = "postgresql+asyncpg://newsmind:newsmind@localhost:5433/newsmind"
    # Empty or "none" = no Redis (serverless hosting): rate limits fall back to in-process counters.
    REDIS_URL: str = "redis://localhost:6379/0"

    # "docker": API + Celery workers + beat (Redis broker). "serverless": API as stateless functions, with no
    # Celery; scheduled work runs as a batch job (`python -m app.jobs.cron`, e.g. from GitHub Actions).
    DEPLOY_MODE: Literal["docker", "serverless"] = "docker"
    # Delete items older than this many days (keeping bookmarked ones and anything in a story with them).
    # 0 keeps everything. Useful on small free database tiers.
    RETENTION_DAYS: int = 0

    # AI runs locally: "ollama" (open-weights model served by Ollama) or "heuristic" (deterministic, extractive).
    # There is no dependency on any hosted/proprietary AI API.
    LLM_PROVIDER: Literal["ollama", "heuristic"] = "heuristic"
    OLLAMA_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3"
    OLLAMA_TIMEOUT_SECONDS: int = 180
    OLLAMA_NUM_CTX: int = 8192
    LLM_MAX_CALLS_PER_MINUTE: int = 30
    # Items published longer ago than this get the fast heuristic analysis instead of the local LLM, so a large
    # backlog (first run, new source) doesn't monopolize local compute. Fresh items always get the LLM.
    LLM_MAX_AGE_DAYS: int = 3

    # Embeddings: "local" (feature hashing, no model needed) or "ollama" (e.g. mxbai-embed-large, 1024-dim).
    EMBEDDING_PROVIDER: Literal["local", "ollama"] = "local"
    OLLAMA_EMBED_MODEL: str = "mxbai-embed-large"
    EMBEDDING_DIM: int = 1024
    # Cosine similarity needed to consider two articles the same event (default depends on embedding provider).
    STORY_SIMILARITY_THRESHOLD: float | None = None
    STORY_TIME_WINDOW_HOURS: int = 72

    # Optional credentials for rate-limited/paid platforms. Everything works without them.
    GITHUB_TOKEN: str = ""
    X_BEARER_TOKEN: str = ""

    # Daily briefing schedule (local time in BRIEFING_TIMEZONE) and breaking-alert threshold.
    BRIEFING_TIMEZONE: str = "UTC"
    BRIEFING_MORNING_HOUR: int = 7
    BRIEFING_EVENING_HOUR: int = 18
    ALERT_DEFAULT_THRESHOLD: int = 75
    ALERT_MAX_PER_USER_PER_DAY: int = 8

    NEWS_API_KEY: str = ""
    GNEWS_API_KEY: str = ""
    GUARDIAN_API_KEY: str = ""
    INGEST_INTERVAL_MINUTES: int = 15
    INGEST_MAX_ITEMS_PER_SOURCE: int = 40
    HTTP_USER_AGENT: str = "AIPulse/1.0 (+AI news aggregator; feed reader)"

    FRONTEND_URL: str = "http://localhost:3000"
    BACKEND_URL: str = "http://localhost:8000"
    CORS_ORIGINS: list[str] = Field(default_factory=list)

    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""

    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "AI Pulse <no-reply@example.com>"

    RATE_LIMIT_AUTH_PER_MINUTE: int = 10
    RATE_LIMIT_AI_PER_MINUTE: int = 20

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def split_origins(cls, v):
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @property
    def cors_origins(self) -> list[str]:
        return self.CORS_ORIGINS or [self.FRONTEND_URL]

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    def _db_parts(self) -> tuple[str, dict[str, str]]:
        from urllib.parse import parse_qsl, urlsplit, urlunsplit

        url = self.DATABASE_URL.strip()
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                url = "postgresql+asyncpg://" + url[len(prefix):]
        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query))
        base = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
        return base, query

    @property
    def async_database_url(self) -> str:
        """asyncpg doesn't understand libpq query options (sslmode, channel_binding); they become connect_args."""
        base, query = self._db_parts()
        keep = {k: v for k, v in query.items() if k not in ("sslmode", "channel_binding", "ssl")}
        from urllib.parse import urlencode

        return base + (f"?{urlencode(keep)}" if keep else "")

    @property
    def db_connect_args(self) -> dict:
        _, query = self._db_parts()
        mode = query.get("sslmode") or query.get("ssl")
        return {"ssl": "require"} if mode in ("require", "verify-ca", "verify-full", "true") else {}

    @property
    def sync_database_url(self) -> str:
        base, query = self._db_parts()
        from urllib.parse import urlencode

        query.pop("ssl", None)
        return base.replace("+asyncpg", "+psycopg2") + (f"?{urlencode(query)}" if query else "")

    @property
    def serverless(self) -> bool:
        return self.DEPLOY_MODE == "serverless"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.is_production and (s.SECRET_KEY.startswith("dev-") or len(s.SECRET_KEY) < 32):
        raise RuntimeError("SECRET_KEY must be set to a strong value (32+ chars) in production")
    return s


settings = get_settings()
