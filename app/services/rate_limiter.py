"""Redis-backed rate limiter with thread-safe in-memory fallback."""

import hashlib
import logging
import threading
import time
from collections import defaultdict

from fastapi import HTTPException, Request
from redis import Redis
from redis.exceptions import RedisError

from app.config import get_settings

logger = logging.getLogger(__name__)

_MEM_LOCK = threading.Lock()
# Maps (scope:client_ip:window_bucket) -> count
_MEM_COUNTERS: dict[str, int] = defaultdict(int)


def reset_in_memory_rate_limits() -> None:
    """Clear in-memory rate-limit counters (intended for unit tests)."""
    with _MEM_LOCK:
        _MEM_COUNTERS.clear()


def _client_identifier(request: Request) -> str:
    """Resolve client IP, respecting X-Forwarded-For when behind a reverse proxy."""
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


def candidate_rate_limit_key(request: Request) -> str:
    """Key authenticated candidate endpoints by hashed session cookie (safe for shared NAT IPs)."""
    token = request.cookies.get("candidate_session", "").strip()
    if token:
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
        return f"csess:{digest}"
    return f"ip:{_client_identifier(request)}"


def _increment_redis(key: str, window_seconds: int) -> int | None:
    """Increment counter in Redis with TTL; return None if Redis is unavailable."""
    settings = get_settings()
    try:
        conn = Redis.from_url(settings.redis_url, socket_connect_timeout=0.5, socket_timeout=1.0)
        count = int(conn.incr(key))
        if count == 1:
            conn.expire(key, window_seconds)
        return count
    except RedisError:
        return None


def enforce_rate_limit(
    request: Request,
    scope: str,
    max_requests: int,
    window_seconds: int | None = None,
    *,
    by_candidate_session: bool = False,
) -> None:
    """
    Enforce a fixed-window rate limit per endpoint scope.
    When by_candidate_session=True, keys by hashed candidate_session cookie so
    candidates sharing one NAT IP do not throttle each other.
    Raises HTTP 429 with Retry-After when exceeded.
    """
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return

    window = window_seconds or settings.rate_limit_window_seconds
    bucket = int(time.time() // window)
    ident = candidate_rate_limit_key(request) if by_candidate_session else _client_identifier(request)
    key = f"rl:{scope}:{ident}:{bucket}"

    count = _increment_redis(key, window)
    if count is None:
        with _MEM_LOCK:
            _MEM_COUNTERS[key] += 1
            count = _MEM_COUNTERS[key]

    if count > max_requests:
        retry_after = max(1, window - int(time.time() % window))
        logger.warning("Rate limit exceeded: scope=%s ident=%s count=%d/%d", scope, ident, count, max_requests)
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please wait a moment and try again.",
            headers={"Retry-After": str(retry_after)},
        )
