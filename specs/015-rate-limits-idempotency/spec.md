# Feature Specification — Shared Rate Limits & Idempotent Writes

**Feature** P2.03 · **Branch** `015-rate-limits-idempotency` · **Created** 2026-12-23 · **Status** Planned

## User Scenarios & Testing

### User Story 1 — Enforce shared multi-instance rate limits (P1)

As a platform operator, I want abuse-sensitive and expensive `/v1/` endpoints protected by one shared Redis-backed rate limiter keyed by user, workspace, API credential, and anonymous IP so limits hold consistently across application instances and degrade safely on Redis failure.

**Independent test.** Configure two app instances sharing one Redis instance, exceed a budget across alternating instances, confirm `429 rate_limited` with `Retry-After` and RFC 9457 Problem Details, and stop Redis to confirm protected endpoints fail closed with `503 service_unavailable` and zero DB side effects.

1. **Given** an authenticated member, workspace, API credential, or anonymous client IP, **when** requests arrive within configured budgets across multiple instances, **then** Redis atomically counts and admits them with no partial counter increments on rejected calls.
2. **Given** any applicable budget window is exhausted, **when** the next request arrives, **then** the server returns `429 rate_limited` (`application/problem+json`) with a positive integer `Retry-After` header matching the remaining window TTL in seconds.
3. **Given** Redis is unreachable or errors during admission, **when** a protected request arrives, **then** the server fails closed with `503 service_unavailable` (`application/problem+json`) and executes no database mutation.

### User Story 2 — Replay critical workspace writes safely with `Idempotency-Key` (P1)

As an integration developer or dashboard client, I want to retry critical workspace mutations with the same `Idempotency-Key` after timeouts or lost responses so I receive the exact original status and body without duplicating side effects or events.

**Independent test.** Execute a workspace-scoped idempotent write with `Idempotency-Key: K1`, then replay the identical request with `K1` and verify identical HTTP status, identical JSON body, `Idempotent-Replayed: true`, and exactly one committed mutation/event. Replay `K1` with a modified body and verify `409 idempotency_key_reused`.

1. **Given** a valid `Idempotency-Key` and request payload, **when** the write commits for the first time, **then** the durable `IdempotencyRecord` transitions to `completed` storing the response status and body for at least 24 hours, and the response omits `Idempotent-Replayed`.
2. **Given** a completed record matching `(workspace_id, caller_type, caller_id, operation, key_digest)` and SHA-256 request fingerprint, **when** the caller retries, **then** the server returns the original status and body with `Idempotent-Replayed: true` and performs no new mutation or event.
3. **Given** an existing record with the same scoped key is still `in_progress`, **when** a duplicate request arrives, **then** the server returns `409 idempotency_in_progress` with `Retry-After: 1` and performs no mutation.
4. **Given** an existing record with the same scoped key has a different request fingerprint (different method, route, or canonical JSON body), **when** a request arrives, **then** the server returns `409 idempotency_key_reused` and performs no mutation.
5. **Given** two distinct callers, two distinct workspaces, or two distinct operations use the same raw key string `K1`, **when** both submit, **then** their scopes do not collide and both succeed independently.

### User Story 3 — Preserve P1.04 & P2.01 compatibility and bound retention (P1)

As a platform operator, I want expired idempotency records purged in bounded batches without unbounded memory growth, while existing P1.04 workspace provisioning receipts and P2.01 credential lifecycle idempotency continue working unchanged.

**Independent test.** Seed expired and active `IdempotencyRecord` rows beyond one batch limit, run the cleanup task, confirm only expired rows up to the bounded batch cap are deleted, and verify existing P1.04 provisioning and P2.01 credential replay tests still pass.

1. **Given** `IdempotencyRecord` rows past `expires_at`, **when** `integrations.purge_expired_idempotency_records` runs, **then** it deletes rows in bounded batches (500 per batch, max 10 batches per run) ordered by `(expires_at, id)` and leaves active rows untouched.
2. **Given** existing P1.04 `ProvisioningReceipt` and P2.01 `CredentialLifecycleEntry` flows, **when** P2.03 ships, **then** platform-scoped provisioning replay and metadata-only credential replay remain unchanged and pass all existing tests.

### Edge Cases

- Raw `Idempotency-Key` values are never persisted in plaintext; only their SHA-256 hex `key_digest` is stored (preventing secret-like client keys from leaking via DB dumps or logs).
- `Idempotency-Key` must match printable ASCII without whitespace (`^[!-~]{1,255}$`). Missing, empty, overly long (`> 255`), or whitespace-containing keys return `400 validation_error` (`field: "idempotency_key"`).
- Canonical JSON hashing treats `{"a":1,"b":2}` and `{"b": 2, "a": 1}` as identical fingerprints, while differing field values, routes, or methods produce different fingerprints.
- Rate-limit Redis keys use `salted_hmac` digests of user ID, workspace ID, credential ID, or source IP; raw emails, IPs, tokens, or keys never appear in Redis keys.
- A failed business write inside the atomic transaction rolls back the `IdempotencyRecord` reservation cleanly so a subsequent retry is not permanently stuck in `in_progress`.
- No database locks are held during external HTTP calls or Redis network calls (rate-limit admission runs before entering `transaction.atomic()`).
- Sensitive responses that contain one-time plaintext secrets (such as P2.01 credential issue/rotate) MUST NOT store plaintext secrets in `IdempotencyRecord.response_body`; P2.01 continues using `CredentialLifecycleEntry` for metadata-only replay.
- `IdempotencyRecord` retention is at least 24 hours (`DEFAULT_RETENTION_HOURS = 24`); after expiry, cleanup removes old records so storage stays bounded.

## Requirements

- **FR-001** Provide one shared Redis-backed rate-limiter utility reusing the atomic Lua `ADMIT` script across `user`, `workspace`, `api_credential`, `source` (anonymous IP), `global`, and compound `account_workspace` scopes with privacy-safe `salted_hmac` keys.
- **FR-002** Reject over-budget requests with `429 rate_limited` (`application/problem+json`, `type: "/errors/rate_limited"`) and a positive integer `Retry-After` header. Fail closed with `503 service_unavailable` on any Redis error before performing mutations.
- **FR-003** Document baseline measured/configured rate-limit budgets and retention settings in `modora/settings.py` and `contracts/rate-limits-idempotency.md`.
- **FR-004** Add the durable `IdempotencyRecord` model in `apps/integrations/models.py` (additive migration `0003_idempotency_record.py`), unique on `(workspace, caller_type, caller_id, operation, key_digest)` with SHA-256 `fingerprint` (`method + route + canonical JSON`), `in_progress` / `completed` state, and `expires_at` (`>= created_at + 24h`).
- **FR-005** Implement a reusable application-layer idempotency service in `apps/integrations/application/idempotency.py` supporting atomic reservation + completion, exact replay (`Idempotent-Replayed: true`), `409 idempotency_in_progress` (`Retry-After: 1`), and `409 idempotency_key_reused`.
- **FR-006** Add a bounded Celery Beat cleanup task (`integrations.purge_expired_idempotency_records`) deleting expired `IdempotencyRecord` rows in batches (500 rows/batch, max 10 batches/run) using an index on `(expires_at, id)`.
- **FR-007** Preserve existing Redis key namespaces/budgets and existing P1.04 (`ProvisioningReceipt`) and P2.01 (`CredentialLifecycleEntry`) replay semantics without breaking backwards compatibility.
- **FR-008** Add zero new Python runtime dependencies and verify concurrency/atomicity against real PostgreSQL (`TransactionTestCase`) and real Redis.

## Invariants & Allowed Transitions

- **Rate-limit atomicity:** All budgets in a single `admit()` call are checked before any counter is incremented. A denied request increments zero counters and returns `retry_after >= 1`.
- **Idempotency key uniqueness:** At most one `IdempotencyRecord` row exists per `(workspace_id, caller_type, caller_id, operation, key_digest)`.
- **Idempotency state machine:**
  - `(none)` → `in_progress` (new request)
  - `in_progress` → `completed` (business mutation commits with `response_status` and `response_body`)
  - `in_progress` → `(none)` (transaction rolls back on failure)
  - `completed` is terminal until `expires_at <= now` (eligible for bounded purge)
- **Secret safety:** Plaintext secrets and raw `Idempotency-Key` values are never persisted in `IdempotencyRecord` or Redis keys.

## Permissions & Security

- `IdempotencyRecord` is strictly workspace- and caller-scoped (`workspace_id`, `caller_type`, `caller_id`). A caller cannot replay or probe another workspace's or another caller's key; cross-scope use behaves as an independent new request.
- Callers must pass authentication, authorization, workspace scoping, and rate limiting **before** inspecting or mutating `IdempotencyRecord` (never leak replay status to unauthorized callers).
- Cleanup task operates internally via Celery Beat with no external HTTP exposure.

## Failure Cases

| Case | HTTP | `code` | Extra header |
| --- | --- | --- | --- |
| Missing/invalid/too-long `Idempotency-Key` | `400` | `validation_error` | — (`errors[].field = "idempotency_key"`) |
| Same key, still executing | `409` | `idempotency_in_progress` | `Retry-After: 1` |
| Same key, different fingerprint | `409` | `idempotency_key_reused` | — |
| Rate-limit budget exhausted | `429` | `rate_limited` | `Retry-After: <seconds>` |
| Redis unavailable during admission | `503` | `service_unavailable` | — |

## Success Criteria

- **SC-001** Shared Redis limiter enforces budgets across multiple client/instance connections for `user`, `workspace`, `api_credential`, and `source` scopes, returns `429 rate_limited` + positive `Retry-After` on overflow, never increments counters on rejection, and fails closed with `503 service_unavailable` on Redis outage with zero DB writes.
- **SC-002** `IdempotencyRecord` migration `0003_idempotency_record.py` applies cleanly, enforces all uniqueness/check constraints on real PostgreSQL, stores zero raw keys, and supports exact replay (`Idempotent-Replayed: true`), `409 idempotency_in_progress` (`Retry-After: 1`), and `409 idempotency_key_reused` with canonical JSON fingerprinting.
- **SC-003** Concurrent PostgreSQL requests with the same `(workspace_id, caller_type, caller_id, operation, key_digest)` execute the mutation exactly once, never leak partial state on rollback, and never collide across different workspaces, callers, or operations.
- **SC-004** Cleanup task removes only expired records in bounded batches (`500` × max `10`), retains active records for at least 24 hours, and `bash scripts/verify-backend.sh` passes with all existing P1.04 and P2.01 suites green.

## Dependencies and Assumptions

- Builds on P2.02 (`specs/014-openapi-contracts/`) Problem Details and `modora/api/transport.py`.
- Reuses `modora/redis_admission.py` and existing Celery/Beat infrastructure in `modora/settings.py`.
- Downstream features (P2.04 webhooks, P2.06 replay, P2.08 external settings, P5–P10 booking/payments) adopt `IdempotencyService` for critical workspace writes.
