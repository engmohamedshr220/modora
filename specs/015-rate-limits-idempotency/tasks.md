# Implementation Tasks — Shared Rate Limits & Idempotent Writes

**Feature** P2.03 · **Branch** `015-rate-limits-idempotency`

[Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [Contract](contracts/rate-limits-idempotency.md) · [Quickstart](quickstart.md)

Follow the phases in order. Marked `[P]` tasks can run independently after their prerequisites.

## Phase 1 — Shared Redis Rate Limiter (User Story 1)

- [X] T001 Extend `modora/redis_admission.py` with `AdmissionDecision(allowed, retry_after)`, `RateLimitUnavailable`, and `SharedRateLimiter(url, namespace, hmac_salt)` reusing the existing atomic Lua `ADMIT` script. **Prerequisite** none. **Done when** `admit(group, budgets)` checks all budgets atomically, hashes identifiers via `salted_hmac`, returns `retry_after >= 1` on rejection without incrementing counters, and raises `RateLimitUnavailable` on `RedisError`.
- [X] T002 [P] [US1] Refactor `apps/identity/infrastructure/rate_limits.py` to delegate `RedisAdmission` and `RecoveryAdmission` to `SharedRateLimiter` while preserving existing namespaces, salts, and typed exceptions (`DependencyUnavailable`, `Admission`). **Prerequisite** T001. **Done when** all existing `apps/identity/tests/test_rate_limits.py` tests pass unchanged.
- [X] T003 [P] [US1] Refactor `apps/workspaces/infrastructure/rate_limits.py` to delegate `WorkspaceAdmission` and `SettingsAdmission` to `SharedRateLimiter` while preserving existing namespaces, salts, and typed exceptions (`Unavailable`, `Admission`). **Prerequisite** T001. **Done when** existing `test_provisioning_rate_limits.py` and `test_settings_rate_limits.py` pass unchanged.
- [X] T004 [P] [US1] Refactor `apps/integrations/infrastructure/credential_admission.py` to delegate `CredentialRateLimits` to `SharedRateLimiter` while preserving existing namespace, salt, and typed exceptions (`CredentialUnavailable`, `CredentialAdmission`). **Prerequisite** T001. **Done when** existing `test_credential_admission.py` passes unchanged.

**Blocking checkpoint.** Complete T001–T004 and verify `uv run ruff check modora/redis_admission.py apps/identity/infrastructure/rate_limits.py apps/workspaces/infrastructure/rate_limits.py apps/integrations/infrastructure/credential_admission.py`.

## Phase 2 — `IdempotencyRecord` Domain, Schema & Application (User Story 2)

- [X] T005 [P] [US2] Create `apps/integrations/domain/idempotency.py` with pure key validation (`^[!-~]{1,255}$`), `hash_key(raw_key)`, `request_fingerprint(method, route, payload)`, allowed `CALLER_TYPES` / `STATUSES`, and `DEFAULT_RETENTION_HOURS = 24`. **Prerequisite** none. **Done when** module imports zero Django packages and handles canonical JSON key ordering, invalid/whitespace/overlong keys, and method/route sensitivity.
- [X] T006 [US2] Add `IdempotencyRecord` model to `apps/integrations/models.py` and generate `apps/integrations/migrations/0003_idempotency_record.py` matching [data-model.md](data-model.md). **Prerequisite** T005. **Done when** migration adds the table with `idempotency_record_scope_unique`, caller/status/shape/expiry check constraints, and `idempotency_record_expiry_idx`, with zero drift (`makemigrations --check --dry-run`).
- [X] T007 [US2] Create `apps/integrations/application/idempotency.py` implementing `IdempotencyScope`, `IdempotencyOutcome`, typed errors (`IdempotencyKeyInvalid`, `IdempotencyInProgress`, `IdempotencyKeyReused`), `IdempotencyService` (`run_atomic`, `reserve`, `complete`, `release`), and `purge_expired_idempotency_records(now=None, *, batch_size=500, max_batches=10)`. **Prerequisite** T006. **Done when** replay returns stored `(response_status, response_body, replayed=True)`, `in_progress` raises `IdempotencyInProgress`, mismatched fingerprint raises `IdempotencyKeyReused`, and failed mutations roll back cleanly.

**Blocking checkpoint.** Complete T005–T007 and verify `uv run ruff check apps/integrations`.

## Phase 3 — Bounded Cleanup & Celery Configuration (User Story 3)

- [X] T008 [US3] Create `apps/integrations/tasks.py` with `@shared_task(name="integrations.purge_expired_idempotency_records")` delegating to `purge_expired_idempotency_records()`, and update `modora/settings.py` to add `IDEMPOTENCY_RETENTION_HOURS = 24`, register `"apps.integrations.tasks"` in `CELERY_IMPORTS`, and schedule hourly cleanup in `CELERY_BEAT_SCHEDULE`. **Prerequisite** T007. **Done when** Celery imports cleanly and task runs bounded batch deletes using `idempotency_record_expiry_idx`.

## Phase 4 — Tests & Verification

- [X] T009 [P] [US1] Add `apps/integrations/tests/test_rate_limiter.py` verifying multi-instance shared Redis enforcement, zero counter increments on rejection, `retry_after >= 1`, HMAC privacy-safe keys (no raw IP/ID in Redis), and `RateLimitUnavailable` on Redis outage. **Prerequisite** T004. **Done when** tests pass against real Redis.
- [X] T010 [P] [US2] [US3] Add `apps/integrations/tests/test_idempotency.py` verifying domain rules, PostgreSQL constraints (no raw key stored, unique scope, valid shapes/expiry), exact replay (`replayed=True`), canonical JSON fingerprint, key reuse conflict, cross-workspace/caller/operation isolation, and bounded batch purge task. **Prerequisite** T008. **Done when** tests pass on PostgreSQL.
- [X] T011 [P] [US2] Add `apps/integrations/tests/test_idempotency_concurrency.py` (`TransactionTestCase`) verifying two concurrent PostgreSQL connections with the same scope/key execute the mutation exactly once, `in_progress` visibility returns `IdempotencyInProgress`, and forced mutation failure rolls back cleanly leaving zero orphaned row. **Prerequisite** T008. **Done when** concurrency tests pass reliably on PostgreSQL.
- [X] T012 Run full backend gate `bash scripts/verify-backend.sh`. **Prerequisite** T009–T011. **Done when** exit code is `0` with ruff, migration drift, staging contract, OpenAPI contract, P1.04, P2.01, and new P2.03 tests all green.

## Dependencies and Implementation Strategy

- T001 unlocks T002–T004 in parallel.
- T005 can start in parallel with Phase 1. T006 → T007 → T008 proceed sequentially.
- T009–T011 can run in parallel after T008; T012 verifies the full gate.
