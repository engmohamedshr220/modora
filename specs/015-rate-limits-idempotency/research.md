# Research — Shared Rate Limits & Idempotent Writes

**Feature** P2.03 · **Branch** `015-rate-limits-idempotency` · **Date** 2026-12-23 · [Specification](spec.md)

## Existing Codebase Findings (Inspected 2026-12-23)

### 1. Shared Redis Lua Script (`modora/redis_admission.py`)
Already contains an atomic fixed-window Lua script `ADMIT`:
- Checks every key in `KEYS` against its limit before incrementing any key.
- If any limit is reached, returns `max(TTL, 1)` without modifying counters.
- Otherwise increments every key and sets `EXPIRE` when `count == 1`, returning `0`.

### 2. Duplicated Admission Adapters Across 3 Apps
All three modules duplicate the exact same `Redis.from_url(..., socket_connect_timeout=2, socket_timeout=2)` + `salted_hmac` + `self.client.eval(ADMIT, ...)` pattern:
- `apps/identity/infrastructure/rate_limits.py` (`RedisAdmission`, `RecoveryAdmission`)
- `apps/workspaces/infrastructure/rate_limits.py` (`WorkspaceAdmission`, `SettingsAdmission`)
- `apps/integrations/infrastructure/credential_admission.py` (`CredentialRateLimits`)

### 3. Existing Idempotency Implementations
- **P1.04 (`apps/workspaces/models.py` → `ProvisioningReceipt`):** Platform-scoped one-to-one receipt keyed on `(account, workspace)` with `key_digest`, `fingerprint`, and `response_body`. Used **before** a workspace exists — must remain untouched.
- **P2.01 (`apps/integrations/models.py` → `CredentialLifecycleEntry`):** Workspace-scoped journal storing `key_digest` and `fingerprint` for `issued` / `rotated` actions with **metadata-only replay** (intentional exception because plaintext secrets cannot be stored or replayed). Must remain untouched.
- **Gap filled by P2.03:** There is no reusable, workspace-scoped, durable `IdempotencyRecord` for general critical mutations (e.g., webhooks, event replay, external settings, future bookings/payments) that need exact original status & body replay with `Idempotent-Replayed: true` and `>= 24h` retention + bounded expiry cleanup.

### 4. Celery Beat Configuration (`modora/settings.py`)
- `CELERY_IMPORTS = ("modora.tasks", "apps.identity.tasks")` (need to add `"apps.integrations.tasks"`).
- `CELERY_BEAT_SCHEDULE` already runs hourly `identity-session-cleanup` (`identity.purge_platform_sessions`).

## Architecture Decisions

### Decision 1 — Extract `SharedRateLimiter` in `modora/redis_admission.py`
- Keep `ADMIT` unchanged and add a small, typed `AdmissionDecision(allowed: bool, retry_after: int)`, `RateLimitUnavailable(Exception)`, and `SharedRateLimiter(url, namespace, hmac_salt)`.
- `SharedRateLimiter.admit(group, budgets)` accepts a sequence of `(scope, identifier, limit, window_seconds)` tuples, hashes every identifier with `salted_hmac(hmac_salt, str(identifier))`, runs `ADMIT` atomically, and fails closed (`RateLimitUnavailable`) on `RedisError`.
- Existing adapters (`WorkspaceAdmission`, `SettingsAdmission`, `CredentialRateLimits`, `RedisAdmission`, `RecoveryAdmission`) delegate to `SharedRateLimiter` with their **exact existing namespaces and `salted_hmac` salts** so no in-flight counters reset on deploy.

### Decision 2 — Keep `IdempotencyRecord` in `apps/integrations/models.py` (migration `0003`)
- Coordinator brief specifies `apps/integrations/models.py` migration `0003_*`.
- Pure rules (key regex validation, canonical SHA-256 fingerprint, state enum, 24h default retention) live in `apps/integrations/domain/idempotency.py` (zero Django imports).
- Application orchestration (`IdempotencyService`) lives in `apps/integrations/application/idempotency.py`, using `django.db.transaction.atomic` and PostgreSQL unique constraint locking.
- Keep `ProvisioningReceipt` (platform-scoped) and `CredentialLifecycleEntry` (one-time secret metadata-only replay) intact.

### Decision 3 — Two-mode safe execution (no DB locks across external I/O)
- `run_atomic(request_scope, payload, execute_fn)`: opens `transaction.atomic()`, inserts `in_progress` row (catching `IntegrityError` to detect concurrent/duplicate key), runs `execute_fn()` inside the same transaction, marks `completed` with `(response_status, response_body, completed_at)`, and commits atomically. Any exception rolls back both business write and `IdempotencyRecord`.
- `reserve(request_scope, payload)` / `complete(...)` / `release(...)`: optional helpers for future operations (such as payment checkout) that need to release DB locks before external HTTP calls, using explicit `in_progress` visibility and `409 idempotency_in_progress` (`Retry-After: 1`).
- Never hold DB locks while calling Redis or external HTTP endpoints.

### Decision 4 — Bounded Celery Beat purge task
- Task `integrations.purge_expired_idempotency_records` in `apps/integrations/tasks.py` runs hourly via `CELERY_BEAT_SCHEDULE`.
- Deletes expired rows (`expires_at <= now`) in bounded chunks (`BATCH_SIZE = 500`, `MAX_BATCHES = 10`, up to 5,000 rows per run) ordered by `(expires_at, id)` using `idempotency_record_expiry_idx`.
- Zero unbounded `.delete()` across the entire table.
