"""Application layer for public offerings and opt-in waitlist (P5.04).

Uses a WaitlistRepository protocol so this module can be wired to the
WaitlistEntry Django model in apps/workspaces/models.py during integration
without creating migration conflicts.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from typing import Any, Protocol

from apps.workspaces.domain.waitlist import (
    OFFERINGS,
    Offering,
    ValidatedWaitlistRequest,
    WaitlistValidationError,
    validate_waitlist_submission,
)

__all__ = [
    "AllowAllRateLimiter",
    "DjangoWaitlistRepository",
    "FailClosedRateLimiter",
    "InMemoryWaitlistRepository",
    "RateLimitExceededError",
    "RateLimiter",
    "RateLimiterUnavailableError",
    "RedisRateLimiter",
    "WaitlistRepository",
    "WaitlistResult",
    "WaitlistService",
    "WaitlistValidationError",
    "build_default_waitlist_service",
    "hash_rate_limit_subject",
]


class RateLimiterUnavailableError(Exception):
    """Raised when the shared rate limiter backend is unavailable (fail closed)."""

    def __init__(self) -> None:
        super().__init__("Waitlist service is temporarily unavailable.")


logger = logging.getLogger(__name__)


class RateLimitExceededError(Exception):
    """Raised when a caller exceeds the waitlist rate limit."""

    def __init__(self, retry_after_seconds: int = 60) -> None:
        super().__init__("Too many waitlist requests. Please try again later.")
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True, slots=True)
class WaitlistResult:
    offering_slug: str
    locale: str
    already_registered: bool
    status: str = "registered"


class WaitlistRepository(Protocol):
    """Persistence contract backed by WaitlistEntry once integrated."""

    def upsert_entry(self, entry: ValidatedWaitlistRequest) -> bool:
        """Persist entry idempotently by fingerprint.

        Returns True when newly created, False when already present.
        """
        ...


class RateLimiter(Protocol):
    """Shared server-side rate-limiter contract (e.g. Redis)."""

    def check_allowed(self, key: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        ...


class DjangoWaitlistRepository:
    """ORM-backed repository using WaitlistEntry with idempotent fingerprint lookup."""

    def upsert_entry(self, entry: ValidatedWaitlistRequest) -> bool:
        from django.db import InterfaceError, OperationalError

        from apps.workspaces.models import WaitlistEntry

        try:
            _, created = WaitlistEntry.objects.get_or_create(
                fingerprint=entry.fingerprint,
                defaults={
                    "email": entry.email,
                    "locale": entry.locale,
                    "offering_slug": entry.offering_slug,
                },
            )
        except (OperationalError, InterfaceError) as exc:
            logger.warning("waitlist.repository_unavailable")
            raise RateLimiterUnavailableError from exc
        return created


class InMemoryWaitlistRepository:
    """Thread-unsafe fallback repository for unit tests only."""

    def __init__(self) -> None:
        self._fingerprints: set[str] = set()

    def upsert_entry(self, entry: ValidatedWaitlistRequest) -> bool:
        if entry.fingerprint in self._fingerprints:
            return False
        self._fingerprints.add(entry.fingerprint)
        return True


class FailClosedRateLimiter:
    """Fail-closed limiter used when shared Redis rate limiting is unavailable."""

    def check_allowed(self, key: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
        raise RateLimiterUnavailableError


def build_default_waitlist_service() -> WaitlistService:
    """Build the default WaitlistService backed by Django ORM and shared Redis."""
    limiter: RateLimiter = FailClosedRateLimiter()
    try:
        import redis
        from django.conf import settings

        cache_cfg = getattr(settings, "CACHES", {}).get("default", {})
        redis_url = cache_cfg.get("LOCATION") or getattr(settings, "REGISTRATION_REDIS_URL", None)
        if isinstance(redis_url, str) and redis_url.startswith(
            ("redis://", "rediss://", "unix://")
        ):
            limiter = RedisRateLimiter(redis.from_url(redis_url))
    except Exception:
        logger.warning("waitlist.rate_limiter_unavailable")
    return WaitlistService(
        repository=DjangoWaitlistRepository(),
        rate_limiter=limiter,
    )


class AllowAllRateLimiter:
    """No-op limiter for unit tests that do not configure Redis."""

    def check_allowed(self, key: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
        return True, 0


class RedisRateLimiter:
    """Atomic fixed-window Redis rate limiter keyed by hashed client identifier."""

    def __init__(self, redis_client: Any, *, prefix: str = "modora:waitlist:rl:") -> None:
        self._redis = redis_client
        self._prefix = prefix

    def check_allowed(self, key: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
        redis_key = f"{self._prefix}{key}"
        try:
            count = int(self._redis.incr(redis_key))
            if count == 1:
                self._redis.expire(redis_key, window_seconds)
            if count > limit:
                ttl = int(self._redis.ttl(redis_key))
                return False, max(ttl, 1)
        except Exception as exc:
            logger.warning("waitlist.rate_limiter_error")
            raise RateLimiterUnavailableError from exc
        return True, 0


def hash_rate_limit_subject(raw_subject: str) -> str:
    """Hash client identifiers so raw IPs are never stored in Redis or logs."""
    return hashlib.sha256(raw_subject.encode("utf-8")).hexdigest()[:32]


class WaitlistService:
    """Use cases for public offering discovery and opt-in waitlist signup."""

    def __init__(
        self,
        repository: WaitlistRepository,
        rate_limiter: RateLimiter | None = None,
        *,
        rate_limit: int = 10,
        window_seconds: int = 60,
        offerings: tuple[Offering, ...] = OFFERINGS,
    ) -> None:
        self._repository = repository
        self._rate_limiter = rate_limiter or AllowAllRateLimiter()
        self._rate_limit = rate_limit
        self._window_seconds = window_seconds
        self._offerings = offerings
        self._offerings_by_slug = {item.slug: item for item in offerings}

    def list_offerings(self) -> tuple[Offering, ...]:
        return self._offerings

    def join_waitlist(
        self,
        *,
        email: object,
        locale: object,
        offering_slug: object,
        consent: object,
        client_key: str,
    ) -> WaitlistResult:
        subject_hash = hash_rate_limit_subject(client_key or "anonymous")
        allowed, retry_after = self._rate_limiter.check_allowed(
            subject_hash,
            limit=self._rate_limit,
            window_seconds=self._window_seconds,
        )
        if not allowed:
            logger.warning("waitlist.rate_limited subject=%s", subject_hash)
            raise RateLimitExceededError(retry_after_seconds=retry_after)

        validated = validate_waitlist_submission(
            email=email,
            locale=locale,
            offering_slug=offering_slug,
            consent=consent,
            offerings_by_slug=self._offerings_by_slug,
        )
        created = self._repository.upsert_entry(validated)
        # Never log email or raw client identifiers.
        logger.info(
            "waitlist.submitted offering=%s locale=%s created=%s",
            validated.offering_slug,
            validated.locale,
            created,
        )
        return WaitlistResult(
            offering_slug=validated.offering_slug,
            locale=validated.locale,
            already_registered=not created,
        )
