# Feature Specification: Reserve Quantities with Expiring Holds (P8.02)

**Feature Branch**: `feat/capacity-reservations`  
**Milestone**: P8.02 — Capacity reservations  
**Created**: 2026-12-26  
**Status**: Ready for implementation  
**Dependencies**: P8.01 (`specs/054-capacity-occurrences/` — `Occurrence`, `capacity_booking` entitlement, `capacity:read`/`capacity:write` scopes, `lock_occurrence_for_capacity`), P3.05 (Scoped Customers), P2.01–P2.06 (Credentials, OpenAPI, Rate Limits, Idempotency, Webhooks), P6.02 (Branch & Department `ActorScope`)

## Overview

Once a workspace defines finite-capacity departures or session occurrences (P8.01), operators, staff, and integrated external clients must reserve a specific seat quantity for a customer as a **time-bounded expiring hold** (`status = "held"`) before final confirmation or payment. While held, those seats immediately consume `Occurrence.reserved_quantity` so concurrent requests cannot oversell remaining capacity (Domain Invariant I6).

This feature introduces the workspace-owned **`CapacityBooking`** entity inside `apps/booking`, atomic hold creation under PostgreSQL row-level locking on `Occurrence` (`SELECT ... FOR UPDATE`) plus conditional capacity-checked updates, mandatory caller-scoped `Idempotency-Key` protection with canonical request fingerprinting, pre-transaction write rate-limit admission and authority/entitlement-before-validation ordering, scoped read/list endpoints with O(1) query count and fail-closed P6.02 `ActorScope`, minimal PII-free transactional `capacity_booking.held` outbox events and workspace audit entries, and a bilingual Arabic/English RTL/LTR dashboard experience.

Confirming holds, manual release/cancellation, automatic/lazy expiry releasing seats exactly once, and the P8 Exit Check scenario build directly on `CapacityBooking` in **P8.03** with zero schema changes to `CapacityBooking` or `Occurrence`.

## User Scenarios & Testing

### User Story 1 — Atomically Hold Seat Quantities on a Scheduled Occurrence (Priority: P1)

An authorized workspace owner or operational staff member (`receptionist` / `provider` within P6.02 `ActorScope`) reserves a positive integer quantity of seats (`quantity >= 1`) for an active workspace customer on a future `scheduled` occurrence with a bounded expiry TTL (`hold_ttl_minutes`, default `15`, range `1..1440`), atomically incrementing `Occurrence.reserved_quantity` and reducing `remaining_capacity`.

**Why this priority**: Preventing overselling while holding finite seats is the core concurrency invariant (I6) of Modora's capacity reservation engine.

**Independent Test**: On a workspace with `capacity_booking` enabled, create a future `scheduled` occurrence with `total_capacity = 10` (`reserved_quantity = 0`) and an active customer `C1`. Reserve `quantity = 4` with default TTL and `Idempotency-Key: "hold-1"` -> returns `201` with `status = "held"`, `quantity = 4`, `hold_expires_at` (`now + 15m`, clamped to `<= occurrence.starts_at`), `occurrence_reserved_quantity = 4`, `occurrence_remaining_capacity = 6`, `ETag: "v1"`, and atomically records `capacity_booking.held` in outbox and audit. Reserve `quantity = 7` with a new key -> fails with `409 capacity_exhausted` leaving `reserved_quantity = 4` and recording zero events. Reserve `quantity = 6` -> succeeds (`reserved_quantity = 10`, `remaining_capacity = 0`).

**Acceptance Scenarios**:

1. **Given** an entitled workspace with an active future `scheduled` occurrence `O1` (`total_capacity = 10`, `reserved_quantity = 0`) and an active customer `C1`, **When** an authorized actor posts `POST /v1/capacity_bookings` with `Idempotency-Key`, `occurrence_id = O1`, `customer_id = C1`, `quantity = 4`, and optional `hold_ttl_minutes = 20`, **Then** a `CapacityBooking` is created in `status = "held"` with `hold_expires_at = min(now + 20m, O1.starts_at)`, `O1.reserved_quantity` atomically increments to `4` (with `O1.version` incremented), the response returns `201` + `ETag: "v1"` + `occurrence_remaining_capacity = 6`, and `capacity_booking.held` is recorded atomically in both the transactional outbox and workspace audit log.
2. **Given** `O1` has `total_capacity = 10` and `reserved_quantity = 8` (`remaining_capacity = 2`), **When** an actor requests a hold for `quantity = 3`, **Then** the request fails atomically with `409 capacity_exhausted`, leaving `O1.reserved_quantity = 8` and recording zero `CapacityBooking`, `Event`, `WorkspaceAuditEntry`, or completed `IdempotencyRecord` rows.
3. **Given** an occurrence whose `status` is `"closed"` or `"cancelled"`, OR a `"scheduled"` occurrence whose `starts_at <= now`, **When** an actor attempts to create a hold, **Then** the request is rejected with `409 invalid_state_transition` without mutating capacity or recording events.
4. **Given** an inactive or cross-workspace `customer_id` (or invalid `quantity <= 0` / `hold_ttl_minutes` outside `1..1440` / missing `Idempotency-Key`), **When** an authorized actor submits the hold request, **Then** it fails with `400 validation_error` without mutating capacity or revealing whether a foreign customer exists.
5. **Given** a workspace where `capacity_booking` is disabled (or never granted), **When** an authorized owner, staff member, or scoped API credential calls any `/v1/capacity_bookings` endpoint (even with missing `Idempotency-Key` or invalid body), **Then** the backend enforces authority and entitlement BEFORE validation and returns `403 entitlement_required`; unauthenticated callers receive `401` and foreign-workspace callers receive `404`.

---

### User Story 2 — Prevent Overselling Under Real PostgreSQL Concurrency & Support Safe Retries (Priority: P1)

When multiple concurrent operators, staff, or external API clients race to hold the final remaining seats of an occurrence—or retry an interrupted hold request with the same `Idempotency-Key`—PostgreSQL row-level locking and durable caller-scoped idempotency ensure total reserved seats NEVER exceed `total_capacity` and retried requests never double-reserve seats.

**Why this priority**: Invariant I6 (`0 <= reserved_quantity <= total_capacity`) and Invariant I11 (idempotent critical mutations) must be proven under real concurrent PostgreSQL connections, never assumed from single-threaded tests.

**Independent Test**: On PostgreSQL (`TransactionTestCase`), create an occurrence with `total_capacity = 5` and launch 4 concurrent threads each attempting to hold `quantity = 2` with distinct `Idempotency-Key`s -> exactly 2 succeed (`201`), 2 fail (`409 capacity_exhausted`), final `reserved_quantity == 4` (`<= 5`), exactly 2 `CapacityBooking` rows, 2 `capacity_booking.held` events, and 2 audit entries exist. Separately, race 3 concurrent threads with the SAME `Idempotency-Key` and identical payload -> exactly 1 booking is created (`reserved_quantity` incremented once), subsequent calls replay `201` + `Idempotent-Replayed: true` (or `409 idempotency_in_progress` while in flight); reusing the same key with a different `quantity` returns `409 idempotency_key_reused` without mutating capacity.

**Acceptance Scenarios**:

1. **Given** an occurrence with `total_capacity = 5` and `reserved_quantity = 0`, **When** 4 concurrent requests each try to hold `quantity = 2` with distinct idempotency keys on independent PostgreSQL connections, **Then** exactly 2 succeed (`201`), 2 fail (`409 capacity_exhausted`), `Occurrence.reserved_quantity` equals `4`, and database constraints never allow `reserved_quantity > total_capacity`.
2. **Given** a completed hold created with `Idempotency-Key: "k1"`, **When** the same caller retries `POST /v1/capacity_bookings` with `"k1"` and an equivalent payload, **Then** the backend returns the original `201` response body and `ETag` with `Idempotent-Replayed: true` without incrementing `reserved_quantity` a second time or emitting a duplicate event.
3. **Given** a completed hold created with `Idempotency-Key: "k1"` and `quantity = 2`, **When** the same caller sends `"k1"` with `quantity = 3` (or different `occurrence_id`/`customer_id`/`hold_ttl_minutes`), **Then** the backend rejects it with `409 idempotency_key_reused` without modifying state.
4. **Given** a Bearer credential or staff membership is revoked concurrently with a hold write or replay attempt, **When** the locked authority check executes before idempotency lookup, **Then** no post-revocation hold commits and a revoked caller cannot replay a prior `Idempotency-Key` response.

---

### User Story 3 — Scoped Read, Filter & Pagination with Fail-Closed ActorScope (Priority: P1)

Workspace owners and operational staff (`receptionist` / `provider`) list and inspect capacity holds within their authorized P6.02 `ActorScope` (derived from each booking's `Occurrence.(branch_id, department_id)`), with cursor pagination, allow-listed indexed filters, O(1) query count, and uniform `404 not_found` concealment for out-of-scope, cross-tenant, or archived-scope targets.

**Why this priority**: Multi-branch venues, tour operators, and academies must isolate branch/department bookings and prevent N+1 query regressions on operational lists.

**Independent Test**: Create Branch A (`Dept 1`, `Dept 2`) and Branch B, occurrences in each, and holds on each. Verify a receptionist scoped to `(Branch A, Dept 1)` can hold seats on Occurrence 1 (in `(Branch A, Dept 1)`), receives uniform `404 not_found` when attempting to hold seats on or read bookings for Occurrences 2 or 3, sees ONLY Occurrence 1's holds in `GET /v1/capacity_bookings`, fails closed with `404` when `Dept 1` is archived, and verify `GET /v1/capacity_bookings` executes an identical O(1) query count for 1 hold vs 15 holds across multiple occurrences and customers.

**Acceptance Scenarios**:

1. **Given** a solo workspace with no branches or departments, **When** the owner or unscoped staff lists or reads holds, **Then** all workspace holds are returned with localized service/location names, customer name, live occurrence capacity figures, and `ETag`.
2. **Given** a `receptionist` or `provider` scoped to `(Branch A, Dept 1)`, **When** they create a hold on an occurrence in `(Branch A, Dept 1)`, **Then** it succeeds (`201`); when they attempt to create a hold on an occurrence in `(Branch A, Dept 2)` or `Branch B`, or inspect a booking on those occurrences, **Then** they receive uniform `404 not_found`.
3. **Given** a staff member whose assigned branch or department is `archived`, **When** they call any `/v1/capacity_bookings` read or write endpoint, **Then** access fails closed with `404 not_found`.
4. **Given** 15 capacity holds across multiple occurrences and customers, **When** an authorized actor calls `GET /v1/capacity_bookings`, **Then** the query count is identical to a 1-row page (O(1), zero N+1 queries) and cursor pagination (`limit`, `cursor`) returns stable `(created_at, id)` pages filtered by `occurrence_id`, `customer_id`, or `status`.

---

### User Story 4 — Dual-Channel Developer API (`capacity:read` / `capacity:write`) & Signed Webhooks (Priority: P2)

External integrations authenticating with Bearer API credentials scoped with `capacity:read` and `capacity:write` can create expiring holds (`source = "api"`) and list/inspect capacity bookings through the exact same application service, entitlement gating, mandatory `Idempotency-Key`, and minimal PII-free signed webhook outbox (`capacity_booking.held`) as the dashboard.

**Why this priority**: Modora requires every business capability to work identically through the Dashboard UI and the documented `/v1` Developer API with signed outbound webhooks.

**Independent Test**: Issue a credential with `capacity:read` and `capacity:write` and subscribe a webhook endpoint to `capacity_booking.held`. Create a hold via Bearer token with `Idempotency-Key`, replay it (`Idempotent-Replayed: true`), inspect it via `GET /v1/capacity_bookings/{id}` and `GET /v1/capacity_bookings?occurrence_id=...`, verify `capacity_booking.held` event payload contains zero PII (no customer name/email/phone, no occurrence title), verify a `capacity:read`-only credential receives `403 permission_denied` on `POST`, verify an `appointments:write` credential receives `403 permission_denied`, and verify cross-tenant IDs return `404 not_found`.

**Acceptance Scenarios**:

1. **Given** a Bearer credential with `capacity:read` and `capacity:write` in an entitled workspace, **When** it calls `POST /v1/capacity_bookings`, `GET /v1/capacity_bookings`, and `GET /v1/capacity_bookings/{id}`, **Then** every operation succeeds with `source = "api"`, `actor_type = "api_credential"`, audit capture, and minimal PII-free `capacity_booking.held` webhook delivery.
2. **Given** a Bearer credential with only `capacity:read` (or unrelated scopes such as `appointments:write`), **When** it calls `POST /v1/capacity_bookings` (or any `/v1/capacity_bookings` route without `capacity:read`), **Then** it is rejected with `403 permission_denied`.
3. **Given** a cross-workspace `occurrence_id` or `booking_id`, **When** a Bearer credential requests it, **Then** it receives uniform `404 not_found` without confirming existence in another tenant.

---

### User Story 5 — Bilingual Arabic/English RTL/LTR Capacity Holds UI (Priority: P2)

Workspace owners and active staff reserve seats with expiring holds for scoped active customers on scheduled occurrences, view live remaining/total seat counts and active holds with expiry timestamps, filter/paginate holds, and recover cleanly from `409 capacity_exhausted`, `409 invalid_state_transition`, and `429`/`503` retries in Arabic (RTL, 320px mobile + desktop) and English (LTR desktop).

**Why this priority**: Operators and receptionists need an intuitive bilingual UI to hold seats during customer inquiries and see remaining capacity update immediately across the dashboard.

**Independent Test**: Run Playwright E2E in English (LTR desktop) and Arabic (RTL 320px mobile + desktop): verify disabled entitlement notice (`403 entitlement_required` without authority loss), select a scheduled occurrence and active customer, reserve `3` seats with custom TTL `20m`, verify live remaining capacity updates in both `WorkspaceCapacityHolds` and `WorkspaceOccurrences`, verify transient `503` retry reuses the same `Idempotency-Key` while editing `quantity` resets the key, verify `409 capacity_exhausted` displays localized recovery feedback and reloads availability, verify filters & pagination, and verify scoped staff hold creation + `404` authority-loss concealment.

**Acceptance Scenarios**:

1. **Given** a workspace where `capacity_booking` is disabled, **When** the owner or staff opens the dashboard, **Then** `WorkspaceCapacityHolds` renders a localized entitlement-unavailable notice without dispatching `workspace-authority-lost`.
2. **Given** an entitled workspace with scheduled occurrences and active customers, **When** an owner or staff member submits a hold in EN or AR, **Then** the UI sends `X-CSRFToken`, `Modora-Workspace`, and a stable per-attempt `Idempotency-Key` (reset on any field edit), displays the new hold with formatted `hold_expires_at` and updated remaining seats, and notifies `WorkspaceOccurrences` to refresh its remaining capacity.
3. **Given** a hold fails with `409 capacity_exhausted`, `409 invalid_state_transition`, or `429`/`503`, **When** the error is returned, **Then** the UI renders localized recovery feedback, refreshes occurrence capacity on `409`, preserves the `Idempotency-Key` on `429`/`503` for safe retry, and conceals workspace content only on real `401`/`404` authority loss.

---

### Edge Cases

- **Hold TTL clamping near departure**: If `occurrence.starts_at` is 6 minutes in the future and the caller omits `hold_ttl_minutes` (default `15`) or passes `hold_ttl_minutes = 30`, the server clamps `hold_expires_at = min(now + timedelta(minutes=ttl), occurrence.starts_at)` so a hold NEVER expires after the occurrence has already started (`hold_expires_at <= occurrence.starts_at` and `hold_expires_at > created_at`).
- **Already-started occurrence**: If `occurrence.starts_at <= now` (even if `status == "scheduled"`), `POST /v1/capacity_bookings` rejects the hold with `409 invalid_state_transition`.
- **Occurrence `version` & `ETag` update**: Incrementing `Occurrence.reserved_quantity` atomically increments `Occurrence.version` and advances `Occurrence.updated_at` so concurrent `PATCH /v1/occurrences/{id}` requests carrying a pre-hold `If-Match` receive `412 precondition_failed` and reload the updated `reserved_quantity` before modifying capacity.
- **Interaction with P8.01 Occurrence guards**: Once at least one hold exists (`reserved_quantity > 0`), P8.01's existing guards automatically protect the hold: `PATCH /v1/occurrences/{id}` rejects reducing `total_capacity < reserved_quantity` (`409 conflict`) and `POST /v1/occurrences/{id}/cancel` rejects cancelling while `reserved_quantity > 0` (`409 invalid_state_transition`).
- **Repeat holds by the same customer**: A returning or group customer MAY hold seats multiple times on the same or different occurrences using distinct `Idempotency-Key`s (idempotency prevents duplicate retries, never legitimate repeat business).
- **Inactive customer**: Referencing a soft-deactivated (`is_active = False`) or foreign-workspace customer fails with `400 validation_error` (`customer_id`).
- **Session write rate limiting**: Pre-transaction `authorize_scoped(..., write=True, lock=False)` enforces Redis session write rate limiting (`429`/`503`) before body validation or database locking.
- **No PII in events or audit entries**: `capacity_booking.held` webhook payloads and `WorkspaceAuditEntry` rows strictly exclude `customer_name`, `full_name`, `email`, `phone`, `notes`, and occurrence `title`.

## Functional Requirements

- **FR-001 (`CapacityBooking` Entity & PostgreSQL Integrity)**: Add `CapacityBooking` to `apps/booking/models.py` (`apps/booking/migrations/0012_capacity_booking.py`) with `id`, `workspace` (FK `PROTECT`), `occurrence` (same-app FK `PROTECT`), strict-DDD `customer_id` (`UUIDField`, zero cross-app ORM FK), `quantity`, `status` (`held`, `confirmed`, `expired`, `cancelled`), `source` (`dashboard`, `api`, `public`), `hold_expires_at`, `confirmed_at`, `cancelled_at`, `expired_at`, `version`, `created_at`, and `updated_at`. Enforce 6 PostgreSQL constraints (`booking_cap_valid_status`, `booking_cap_valid_source`, `booking_cap_positive_quantity`, `booking_cap_status_shape`, `booking_cap_positive_version`, `booking_cap_valid_timestamps`) and 4 indexes (including partial `booking_cap_due_expiry_idx` on `status="held"` for P8.03).
- **FR-002 (RBAC Permissions & Existing Entitlement/Scopes Reuse)**: Add `READ_CAPACITY_BOOKINGS = "capacity_bookings:read"` (`_STAFF_OPERATIONAL`) and `WRITE_CAPACITY_BOOKINGS = "capacity_bookings:write"` (`_STAFF_OPERATIONAL`) to `apps/workspaces/domain/permissions.py`. Reuse P8.01's `CAPACITY_BOOKING` entitlement (`capacity_booking`) and `CAPACITY_READ` / `CAPACITY_WRITE` Bearer credential scopes (`capacity:read` / `capacity:write`) with zero changes to `WorkspaceEntitlement` or `ApiCredential`.
- **FR-003 (Strict-DDD Customer Selectors — O(1) Query Count)**: Add `apps/customers/application/capacity_customers.py` exposing `CapacityCustomerInfo`, `get_active_capacity_customer(workspace_id, customer_id)`, and O(1) batched `get_capacity_customer_map(workspace_id, customer_ids)` so `apps/booking` never imports `apps/customers/models.py` and `GET /v1/capacity_bookings` executes O(1) queries.
- **FR-004 (Pure Domain Validation Rules)**: Add `apps/booking/domain/capacity_bookings.py` (pure Python stdlib only — zero Django/DRF/Redis/Celery/cross-app imports) defining status/source enums, `MIN_HOLD_QUANTITY = 1`, `MAX_HOLD_QUANTITY = 100_000`, `DEFAULT_HOLD_TTL_MINUTES = 15`, `MIN_HOLD_TTL_MINUTES = 1`, `MAX_HOLD_TTL_MINUTES = 1440`, `validate_hold_create`, `validate_capacity_booking_status_filter`, `compute_hold_expiry(now, hold_ttl_minutes, occurrence_starts_at)`, and `format_etag`.
- **FR-005 (Atomic Hold Creation & Scoped Read APIs)**: Expose 2 paths / 3 operations under `/v1/capacity_bookings`:
  - `POST /v1/capacity_bookings`: requires `Idempotency-Key` (`400` if missing/invalid), enforces pre-transaction write rate-limit admission + authority/entitlement-before-validation, locks `Workspace` -> `Membership`/`ApiCredential` -> `IdempotencyRecord` -> `Occurrence` (`SELECT ... FOR UPDATE`), validates `ActorScope` (`404`), active customer (`400`), `status == "scheduled"` & `starts_at > now` (`409 invalid_state_transition`), atomic capacity check + conditional update (`409 capacity_exhausted`) bumping `Occurrence.reserved_quantity` and `Occurrence.version`, creates `CapacityBooking(status="held")`, records transactional `capacity_booking.held` event + audit, and returns `201` + `ETag: "v1"` (`Idempotent-Replayed: true` on replay).
  - `GET /v1/capacity_bookings`: cursor-paginated (`limit` 1..100 default 25, `(created_at ASC, id ASC)` order via `SignedCursorCodec("booking.capacity_bookings.cursor")`), allow-listed filters (`occurrence_id`, `customer_id`, `status`), server-side `ActorScope` filtering on `occurrence.(branch_id, department_id)`, O(1) batched display enrichment.
  - `GET /v1/capacity_bookings/{id}`: scoped single read returning `200` + `ETag: "v<version>"` (uniform `404` if out of scope or cross-tenant).
- **FR-006 (Transactional Events & Audit Capture)**: Register `"capacity_booking.held"` in `apps/integrations/domain/webhooks.py`, add `record_capacity_booking_event(...)` in `apps/integrations/application/events.py`, register `CAPACITY_BOOKING_HELD` / `CAPACITY_BOOKING_AUDIT_ACTIONS` in `apps/workspaces/domain/audit.py`, `support_access.py`, `models.py` (`apps/workspaces/migrations/0011_capacity_booking_audit.py`), and add PII-guarded `record_capacity_booking_audit(...)` in `apps/workspaces/application/audit.py`.
- **FR-007 (Rate Limiting, Session Transport, OpenAPI 3.1.0 & Staging Proxy)**: Wire `capacity_booking_service()` with dedicated Redis namespace `"modora:booking:capacity_bookings:v1"` in `apps/booking/bootstrap.py`, add `/v1/capacity_bookings` to `is_catalog_path` in `apps/identity/api/session_transport.py`, register both paths / 3 operations and 3 schemas in `modora/api/openapi.py` (`100 -> 102` paths, `133 -> 136` operations), and add `capacity_bookings` to `deploy/staging/nginx.conf`.
- **FR-008 (Bilingual AR/EN RTL/LTR Dashboard UI)**: Build `frontend/src/workspaces/capacityBookingApi.ts` and `frontend/src/workspaces/WorkspaceCapacityHolds.tsx`, wire live refresh sync in `WorkspaceOccurrences.tsx`, mount `WorkspaceCapacityHolds` in `WorkspacePage.tsx` (both owner and staff dashboards), add EN/AR `capacityBookingMessages` in `frontend/src/i18n/messages.ts`, update catch-all mock routes in existing Playwright specs, and add comprehensive EN/AR RTL/LTR Playwright E2E coverage in `frontend/tests/workspace-capacity-holds.spec.ts`.

## Key Entities

- **CapacityBooking (`booking.CapacityBooking`)**: Workspace-owned quantity reservation on an `Occurrence` for a `customer_id` (`quantity >= 1`, `status` starting at `held`, `hold_expires_at`, lifecycle timestamps for P8.03, `source`, `version`, `created_at`, `updated_at`).
- **Occurrence (`booking.Occurrence`)**: Existing P8.01 entity whose `reserved_quantity` and `version` are atomically incremented under `SELECT ... FOR UPDATE` when a hold is created.
- **WorkspaceAuditEntry (`workspaces.WorkspaceAuditEntry`)**: Extended with `capacity_booking.held`.

## Success Criteria

- **SC-001 (Atomic Hold Creation & Scoped Reads)**: Authorized owners, scoped staff, and Bearer credentials (`capacity:read`/`capacity:write`) can hold seat quantities with bounded TTL (`hold_expires_at <= occurrence.starts_at`), inspect and paginate holds in O(1) queries with live occurrence capacity figures, enforce `capacity_booking` entitlement and authority-before-validation ordering, and emit minimal PII-free `capacity_booking.held` outbox events and audit entries.
- **SC-002 (Real PostgreSQL Oversell & Concurrency Prevention)**: Under real PostgreSQL `TransactionTestCase` contention, concurrent holds racing for the final seats NEVER exceed `Occurrence.total_capacity` (Invariant I6), returning exact `201` winners and `409 capacity_exhausted` losers; concurrent same-key retries execute once (`201` + `Idempotent-Replayed: true`); payload mismatch returns `409 idempotency_key_reused`; concurrent credential/membership revocation prevents both post-revocation commits and idempotent replays.
- **SC-003 (Multi-Tenancy, RBAC & Fail-Closed Scope Isolation)**: Branch- and department-scoped staff can hold and read ONLY on in-scope occurrences, receive uniform `404 not_found` for out-of-scope or cross-tenant IDs, and fail closed with `404` when their assigned branch/department is archived; unrelated Bearer scopes (`appointments:write`, `capacity:read` on write) return `403 permission_denied`.
- **SC-004 (Contract, Security & Regression Gates)**: OpenAPI (`102` paths / `136` operations), staging Nginx contract, migration drift checks, full PostgreSQL + Redis backend suite, Ruff, Gitleaks, frontend format/lint/typecheck/build, and full Playwright E2E suite (including new AR/EN RTL/LTR hold tests at 320px and desktop) all pass with zero failures.

## Assumptions & Scope Boundaries

- **Included in P8.02**: `CapacityBooking` model/migration (pre-shaped for P8.03 states + partial expiry index), atomic hold creation under `Occurrence` row lock, mandatory `Idempotency-Key`, scoped list/detail reads, `capacity_booking.held` outbox event & audit entry, strict-DDD `apps/customers/application/capacity_customers.py` selectors, OpenAPI/staging updates, and bilingual AR/EN RTL/LTR `WorkspaceCapacityHolds` UI.
- **Deferred to P8.03 (`Confirm, expire or release seats atomically`)**: Confirming an active hold (`POST /v1/capacity_bookings/{id}/confirm`), manually releasing/cancelling a hold or confirmed booking (`POST /v1/capacity_bookings/{id}/cancel` or `/release`), automatic Celery/Beat expired-hold sweep and lazy expiry releasing `Occurrence.reserved_quantity` exactly once, `capacity_booking.{confirmed,expired,cancelled}` events/audits, and the P8 Exit Check concurrent last-seat + event/training scenario walkthrough.
- **Out of Scope**: Unauthenticated public visitor capacity holding (requires public profile capacity discovery + customer identity policy wiring; can be layered cleanly on `CapacityBookingService` later), per-attendee `Participant` manifest records (optional additive extension when needed), and payment checkout/refunds (P10).
