"""Configurable sliding-window login rate limiter.

WARNING: `InMemoryLoginRateLimiter` is for local development and single-process
unit testing ONLY. In multi-worker or multi-replica production deployments (e.g.,
Railway), replace it with a shared backend implementing `LoginRateLimiter`
(such as Redis or PostgreSQL-backed atomic counters).
"""

from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import hashlib
from typing import Protocol


class LoginRateLimiter(Protocol):
    """Shared rate-limiter interface for development and production backends."""

    def is_rate_limited(
        self, identifier: str, *, now: datetime | None = None
    ) -> bool: ...

    def record_failure(
        self, identifier: str, *, now: datetime | None = None
    ) -> int: ...

    def reset(self, identifier: str) -> None: ...


class InMemoryLoginRateLimiter:
    """Development-only in-memory sliding-window login rate limiter."""

    def __init__(
        self, *, max_attempts: int = 5, window_seconds: int = 300
    ) -> None:
        self._max_attempts = max_attempts
        self._window = timedelta(seconds=window_seconds)
        self._attempts: dict[str, deque[datetime]] = defaultdict(deque)

    @staticmethod
    def _hash_key(identifier: str) -> str:
        # Hash key so raw emails/IPs are not retained in rate-limiter memory maps
        return hashlib.sha256(identifier.strip().lower().encode("utf-8")).hexdigest()

    def _prune(self, key_hash: str, now: datetime) -> deque[datetime]:
        bucket = self._attempts[key_hash]
        cutoff = now - self._window
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return bucket

    def is_rate_limited(
        self, identifier: str, *, now: datetime | None = None
    ) -> bool:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        key_hash = self._hash_key(identifier)
        bucket = self._prune(key_hash, current)
        return len(bucket) >= self._max_attempts

    def record_failure(
        self, identifier: str, *, now: datetime | None = None
    ) -> int:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        key_hash = self._hash_key(identifier)
        bucket = self._prune(key_hash, current)
        bucket.append(current)
        return len(bucket)

    def reset(self, identifier: str) -> None:
        key_hash = self._hash_key(identifier)
        self._attempts.pop(key_hash, None)
