# Implementation Plan — Shared Rate Limits & Idempotent Writes

**Feature** P2.03 · **Branch** `015-rate-limits-idempotency` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Consolidate Modora's duplicated Redis admission adapters onto a single `SharedRateLimiter` in `modora/redis_admission.py`, add the reusable durable `IdempotencyRecord` model in `apps/integrations/models.py` (migration `0003_idempotency_record.py`), implement pure idempotency policy + application orchestration (`IdempotencyService`), and add a bounded hourly Celery Beat cleanup task. Existing P1.04 and P2.01 flows keep their namespaces and replay semantics untouched.

## Technical Context

- Python 3.12, Django 5.2, PostgreSQL, Redis, Celery/Beat. **Zero new dependencies.**
- One additive migration: `apps/integrations/migrations/0003_idempotency_record.py` (table starts empty).
- Reuses existing Lua `ADMIT` script in `modora/redis_admission.py` with `salted_hmac` keys and fail-closed `RedisError` handling.
- Pure domain rules in `apps/integrations/domain/idempotency.py` (zero Django imports).
- Application orchestration in `apps/integrations/application/idempotency.py` using short PostgreSQL transactions and unique constraint conflict handling.
- Bounded cleanup via `apps/integrations/tasks.py` registered in `CELERY_IMPORTS` and `CELERY_BEAT_SCHEDULE`.

## Constitution Check

| Gate | Design |
| --- | --- |
| Ownership and layers | `domain/idempotency.py` is pure Python; `application/idempotency.py` owns transactions and scoped ORM access; `modora/redis_admission.py` is shared infrastructure; `tasks.py` delegates to application cleanup function. |
| Tenant scope | `IdempotencyRecord` unique key includes `(workspace, caller_type, caller_id, operation, key_digest)`. Caller auth/RBAC/rate-limit runs before checking idempotency. |
| Secret handling | Raw `Idempotency-Key` is never stored (only SHA-256 `key_digest`). Redis keys use `salted_hmac` digests only. P2.01 one-time secrets remain excluded from `IdempotencyRecord`. |
| Concurrency & locks | Atomic Redis Lua `ADMIT` prevents race increments. DB unique constraint + short `transaction.atomic()` prevents duplicate writes. Zero DB locks held during Redis or external HTTP calls. |
| Resource bounds | `IDEMPOTENCY_RETENTION_HOURS = 24`; purge task processes at most 10 batches of 500 rows per run using `idempotency_record_expiry_idx`. |
| Compatibility | Existing Redis namespaces/salts, `ProvisioningReceipt`, and `CredentialLifecycleEntry` remain completely untouched. |

## Project Structure

| Path | Responsibility |
| --- | --- |
| `modora/redis_admission.py` | Keep `ADMIT`; add `AdmissionDecision`, `RateLimitUnavailable`, and `SharedRateLimiter(url, namespace, hmac_salt)`. |
| `apps/identity/infrastructure/rate_limits.py` | Delegate `RedisAdmission` and `RecoveryAdmission` to `SharedRateLimiter` with existing namespace & salt. |
| `apps/workspaces/infrastructure/rate_limits.py` | Delegate `WorkspaceAdmission` and `SettingsAdmission` to `SharedRateLimiter` with existing namespaces & salts. |
| `apps/integrations/infrastructure/credential_admission.py` | Delegate `CredentialRateLimits` to `SharedRateLimiter` with existing namespace & salt. |
| `apps/integrations/domain/idempotency.py` | Pure key validation, `key_digest`, canonical JSON `request_fingerprint`, caller/status enums, retention constant (`24h`). |
| `apps/integrations/models.py` | Add `IdempotencyRecord` model with unique, check constraints, and `(expires_at, id)` index. |
| `apps/integrations/migrations/0003_idempotency_record.py` | Additive migration creating `IdempotencyRecord`. |
| `apps/integrations/application/idempotency.py` | `IdempotencyScope`, `IdempotencyOutcome`, typed errors (`IdempotencyKeyInvalid`, `IdempotencyInProgress`, `IdempotencyKeyReused`), `IdempotencyService` (`run_atomic`, `reserve`, `complete`, `release`), and `purge_expired_idempotency_records(batch_size=500, max_batches=10)`. |
| `apps/integrations/tasks.py` | Celery task `integrations.purge_expired_idempotency_records` delegating to application cleanup. |
| `modora/settings.py` | Add `IDEMPOTENCY_RETENTION_HOURS = 24`, add `"apps.integrations.tasks"` to `CELERY_IMPORTS`, schedule hourly cleanup in `CELERY_BEAT_SCHEDULE`. |
| `apps/integrations/tests/test_rate_limiter.py` | Multi-instance shared Redis tests, zero-increment rejection, `Retry-After`, fail-closed `503`/exception on Redis error. |
| `apps/integrations/tests/test_idempotency.py` | Unit + PostgreSQL storage/constraint tests, exact replay, canonical fingerprint, key reuse, scope isolation, bounded cleanup task. |
| `apps/integrations/tests/test_idempotency_concurrency.py` | `TransactionTestCase` verifying concurrent same-key execution executes once, rollback leaves no stuck row, and `in_progress` returns conflict. |

## Execution Order

1. Add `SharedRateLimiter` to `modora/redis_admission.py` and delegate the 3 existing app adapters cleanly.
2. Add `domain/idempotency.py`, `IdempotencyRecord` model, and migration `0003_idempotency_record.py`.
3. Add `application/idempotency.py`, `tasks.py`, and Celery/retention config in `modora/settings.py`.
4. Add targeted tests (`test_rate_limiter.py`, `test_idempotency.py`, `test_idempotency_concurrency.py`) and run full verification (`bash scripts/verify-backend.sh`).

## Planning Artifacts

[Research](research.md) · [Data model](data-model.md) · [Contract](contracts/rate-limits-idempotency.md) · [Quickstart](quickstart.md) · [Tasks](tasks.md)
