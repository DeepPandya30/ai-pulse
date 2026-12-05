"""Fixed-window rate limiting and provider quotas backed by Redis, with an in-process fallback.

The in-process fallback keeps the app usable (and tests runnable) when Redis is unavailable;
in that case limits are per-process rather than global.
"""

import time
from collections import defaultdict
from datetime import UTC, datetime

import redis
from fastapi import HTTPException, Request, status

from app.core.config import settings

_client: redis.Redis | None = None
_retry_at = 0.0
_local: dict[str, tuple[int, float]] = defaultdict(lambda: (0, 0.0))


def get_redis() -> redis.Redis | None:
    """The shared Redis client, or None when Redis isn't configured or reachable. A failed connection is retried
    at most every 30 s so an absent Redis doesn't add a connect timeout to every request."""
    global _client, _retry_at
    if settings.REDIS_URL.strip().lower() in ("", "none", "off", "disabled"):
        return None
    if _client is None:
        if time.monotonic() < _retry_at:
            return None
        try:
            c = redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=0.5, socket_timeout=0.5)
            c.ping()
            _client = c
        except redis.RedisError:
            _retry_at = time.monotonic() + 30
            return None
    return _client


def hit(key: str, window_seconds: int) -> int:
    """Increment the counter for `key` in the current window and return the new count."""
    r = get_redis()
    if r is not None:
        try:
            pipe = r.pipeline()
            pipe.incr(key)
            pipe.expire(key, window_seconds, nx=True)
            count, _ = pipe.execute()
            return int(count)
        except redis.RedisError:
            pass
    count, reset_at = _local[key]
    now = time.monotonic()
    if now >= reset_at:
        count, reset_at = 0, now + window_seconds
    _local[key] = (count + 1, reset_at)
    return count + 1


def reset_local() -> None:
    """Test helper: clear in-process counters and (test environment only) the Redis test database."""
    _local.clear()
    r = get_redis()
    if r is not None and settings.APP_ENV == "test":
        r.flushdb()


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limiter(bucket: str, per_minute: int):
    """FastAPI dependency factory: limit requests per client IP per minute."""

    def dependency(request: Request) -> None:
        if settings.APP_ENV == "test" and not request.headers.get("x-test-rate-limit"):
            return
        window = int(time.time() // 60)
        count = hit(f"rl:{bucket}:{client_ip(request)}:{window}", 60)
        if count > per_minute:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests, please slow down.")

    return dependency


# Daily request quotas for third-party news providers (free-tier defaults).
PROVIDER_DAILY_QUOTA = {"newsapi": 100, "gnews": 100, "guardian": 500, "x": 300, "github": 1000, "huggingface": 2000}


def consume_provider_quota(provider: str) -> bool:
    """Returns False if the provider's daily quota is exhausted."""
    limit = PROVIDER_DAILY_QUOTA.get(provider)
    if limit is None:
        return True
    day = datetime.now(UTC).strftime("%Y%m%d")
    return hit(f"quota:{provider}:{day}", 86400) <= limit


def llm_call_allowed() -> bool:
    """Global per-minute LLM call budget so a backlog cannot burst past the provider's rate limits."""
    window = int(time.time() // 60)
    return hit(f"llm:calls:{window}", 60) <= settings.LLM_MAX_CALLS_PER_MINUTE
