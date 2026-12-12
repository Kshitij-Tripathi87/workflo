"""Rate limiting — per-tenant and per-IP (SOC 2 CC6.1 / CC7.1).

Two backends behind one interface:

  InMemoryRateLimiter  — single-process default (dev/test). Sliding-window
                         counters keyed by an arbitrary string (tenant
                         ``project_id``, caller IP, ...). A cold restart
                         resets limits — acceptable for single-instance
                         deployments; HA deployments must use Redis.
  RedisRateLimiter     — multi-instance. Sliding window for login, fixed for other quotas,
                         so limits hold across control-plane replicas
                         (INCR is atomic server-side).

For multi-tenancy the important property is the KEY: run submission is
limited per *project* (one tenant cannot starve the shared workers), while
auth attempts are limited per *IP* (credential stuffing defense before a
tenant context exists).
"""

from __future__ import annotations

import secrets
import threading
import time
from typing import Protocol

from app.core.config import settings


class RateLimiter(Protocol):
    def hit(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Record one attempt under ``key``.

        Returns (allowed, retry_after_seconds). ``retry_after_seconds`` is 0
        when allowed; otherwise seconds until the oldest attempt leaves the
        window.
        """


class InMemoryRateLimiter:
    """Sliding-window, process-local limiter."""

    def __init__(self) -> None:
        self._buckets: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            timestamps = [t for t in self._buckets.get(key, []) if now - t < window_seconds]
            if len(timestamps) >= limit:
                oldest = timestamps[0]
                retry_after = int(window_seconds - (now - oldest)) + 1
                self._buckets[key] = timestamps
                return False, max(retry_after, 1)
            timestamps.append(now)
            self._buckets[key] = timestamps
            return True, 0

    def clear(self) -> None:
        """Reset all buckets — test isolation hook."""
        with self._lock:
            self._buckets.clear()


# Use server time and a unique member per admission. The sorted set holds at
# most five live login attempts. Denials never extend the oldest attempt.
_LOGIN = """
local t = redis.call('TIME')
local now = tonumber(t[1])*1000 + math.floor(tonumber(t[2])/1000)
local window = tonumber(ARGV[2])*1000
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now-window)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[1]) then
    local first = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
    return math.max(1, math.ceil((tonumber(first[2])+window-now)/1000))
end
redis.call('ZADD', KEYS[1], now, ARGV[3])
redis.call('PEXPIRE', KEYS[1], window)
return 0
"""


class RedisRateLimiter:
    """Atomic login quota shared across API processes."""

    def __init__(self, redis_url: str) -> None:
        import redis as redis_lib
        from redis.backoff import NoBackoff
        from redis.retry import Retry

        tls = {"ssl_check_hostname": True, "ssl_cert_reqs": "required"} if redis_url.startswith("rediss://") else {}
        self._client = redis_lib.Redis.from_url(
            redis_url, socket_connect_timeout=2, socket_timeout=2,
            retry=Retry(NoBackoff(), 0), **tls,
        )

    def hit(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        if key.startswith("auth.login:"):
            wait = int(self._client.eval(
                _LOGIN, 1, f"rl:sliding:{key}", limit, window_seconds, secrets.token_hex(16)
            ))
            return wait == 0, wait
        rkey = f"rl:{key}"
        # INCR is atomic; the first hit of a window sets its TTL.
        count = int(self._client.incr(rkey))
        if count == 1:
            self._client.expire(rkey, window_seconds)
        if count > limit:
            ttl = int(self._client.ttl(rkey))
            return False, max(ttl, 1)
        return True, 0


_limiter: RateLimiter | None = None
_limiter_lock = threading.Lock()


def get_rate_limiter() -> RateLimiter:
    """Process-wide limiter. Redis when configured, in-memory otherwise."""
    global _limiter
    if _limiter is None:
        with _limiter_lock:
            if _limiter is None:
                if settings.redis_url:
                    _limiter = RedisRateLimiter(settings.redis_url)
                else:
                    _limiter = InMemoryRateLimiter()
    return _limiter


def verify_shared_limiter() -> None:
    """Exercise the actual quota script, including required Redis ACLs."""
    try:
        limiter = get_rate_limiter()
        if not isinstance(limiter, RedisRateLimiter):
            raise TypeError
        key = "auth.login:probe:" + secrets.token_hex(16)
        if not limiter.hit(key, 1, 5)[0] or limiter.hit(key, 1, 5)[0]:
            raise RuntimeError
    except Exception:  # noqa: BLE001 - suppress connection details in startup logs
        raise RuntimeError("Shared login quota unavailable") from None


def reset_rate_limits() -> None:
    """Test isolation: forget all current-window state."""
    limiter = get_rate_limiter()
    if isinstance(limiter, InMemoryRateLimiter):
        limiter.clear()


# ---- Endpoint helpers ------------------------------------------------------

# Auth: brute-force defense before any tenant context exists.
LOGIN_LIMIT = 5
LOGIN_WINDOW_SECONDS = 300


def check_login_rate_limit(ip: str) -> tuple[bool, int]:
    """5 login attempts per IP per 5 minutes."""
    return get_rate_limiter().hit(f"auth.login:{ip}", LOGIN_LIMIT, LOGIN_WINDOW_SECONDS)


# Credential endpoints (`/oauth/token`, `/oauth/revoke`) are unauthenticated and
# must PBKDF2-compare the supplied secret against stored hashes. Without a
# ceiling, a caller can force that comparison work at will. The window is
# deliberately generous: the device flow legitimately polls every few seconds.
CREDENTIAL_LIMIT = 120
CREDENTIAL_WINDOW_SECONDS = 60


def check_credential_rate_limit(ip: str, endpoint: str) -> tuple[bool, int]:
    """Per-IP ceiling for unauthenticated credential endpoints."""
    return get_rate_limiter().hit(
        f"auth.credential:{endpoint}:{ip}", CREDENTIAL_LIMIT, CREDENTIAL_WINDOW_SECONDS
    )


def check_tenant_rate_limit(project_id: str, action: str = "runs.create") -> tuple[bool, int]:
    """Per-tenant run submission ceiling. One noisy project cannot consume
    the whole worker capacity — blast-radius containment for multi-tenancy."""
    return get_rate_limiter().hit(
        f"{action}:{project_id}",
        settings.rate_limit_runs_per_minute,
        60,
    )
