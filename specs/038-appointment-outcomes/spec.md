# Record appointment attendance, completion, and no-show

**Branch** `feat/appointments`  
**Milestone** P4.11  
**Status** Ready for implementation

## User stories

1. An authorized workspace operator (dashboard session or `appointments:write` API credential) checks in a `confirmed` appointment (`POST /v1/appointments/{id}/check_in`). The appointment transitions to `checked_in`, continues occupying its buffered slot, and records one `appointment.checked_in` event.
2. After service delivery, the operator marks a `checked_in` appointment as `completed` (`POST /v1/appointments/{id}/complete`). The appointment moves to terminal `completed` status and records one `appointment.completed` event.
3. When a customer does not arrive at or after `starts_at`, the operator marks a `confirmed` appointment as `no_show` (`POST /v1/appointments/{id}/no_show`). The appointment moves to terminal `no_show` status, releases any remaining buffered occupancy, and records one `appointment.no_show` event.
4. Attempting an invalid transition (for example completing a `confirmed` appointment without checking in, marking `no_show` before `starts_at`, or acting on a `requested`, `cancelled`, `declined`, `expired`, `completed`, or `no_show` appointment) fails with `409 invalid_state_transition` with no mutation and no event.
5. Retrying an outcome action with the same `Idempotency-Key` after a lost response returns the original `200` response with `Idempotent-Replayed: true` and emits no duplicate event.

## Requirements

- **FR-001** Provide operator-only dual-channel endpoints `POST /v1/appointments/{id}/check_in`, `POST /v1/appointments/{id}/complete`, and `POST /v1/appointments/{id}/no_show` for session callers (`appointments:write`, CSRF + same-origin, `Modora-Workspace`) and Bearer credentials (`appointments:write`), requiring the `appointment_booking` entitlement, empty query string, empty body, and optional `Idempotency-Key`.
- **FR-002** Enforce pure domain transition rules under the workspace lock:
  - `check_in`: `confirmed -> checked_in` (early arrival check-in before `starts_at` is permitted).
  - `complete`: `checked_in -> completed` (terminal).
  - `no_show`: `confirmed -> no_show` (terminal), strictly requiring `now >= starts_at`.
  - Any other prior state or `now < starts_at` on `no_show` fails with `409 invalid_state_transition`.
- **FR-003** Increment `version += 1` and advance `updated_at` monotonically on each committed transition. Return `200 OK` with `ETag: "v<version>"` and the updated `Appointment` snapshot.
- **FR-004** Support optional caller-scoped durable `Idempotency-Key` with shared `operation="appointment.outcome"` and per-action `route` + `payload` so exact retries replay `200` + `Idempotent-Replayed: true` while cross-action or cross-appointment key reuse returns `409 idempotency_key_reused`.
- **FR-005** Add `"appointment.checked_in"`, `"appointment.completed"`, and `"appointment.no_show"` to `ALLOWED_EVENT_TYPES` in `apps/integrations/domain/webhooks.py`. Record one allowlisted non-PII event with `previous_status` inside the same database transaction. Rollback on event failure leaves state unchanged and removes any in-flight idempotency record.
- **FR-006** Enforce strict tenant isolation: cross-tenant or absent appointment IDs return `404 not_found` identically.
- **FR-007** Extend the bilingual (EN/AR, RTL/LTR) dashboard appointments panel with status filter tabs (`requested`, `confirmed`, `checked_in`) and accessible Check in, Complete, and Mark no-show controls using per-intent UUID4 `Idempotency-Key` retry recovery and `409` list refresh.

## Acceptance criteria

- **SC-001** Session and Bearer callers execute `confirmed -> checked_in -> completed` and `confirmed -> no_show` (at/after `starts_at`), receiving `200`, incremented `version`, updated `ETag`, and matching non-PII webhook events.
- **SC-002** Automated PostgreSQL tests verify `no_show` time boundary (`starts_at - 1µs` returns `409`; `starts_at` returns `200`), invalid prior states (`409`), occupancy semantics (`checked_in` stays occupied; `completed` and `no_show` release remaining occupancy), cross-tenant `404`, missing entitlement `403`, missing scope/CSRF `403`, idempotent replay/reuse/revoked-caller denial, webhook allowlist, and rollback on event failure.
- **SC-003** Real PostgreSQL `TransactionTestCase` concurrency tests prove that racing `check_in` vs `no_show` on a `confirmed` appointment (and racing `complete` vs `complete` with distinct keys on a `checked_in` appointment) yields `[200, 409]` (`invalid_state_transition`) and exactly one committed event.
- **SC-004** OpenAPI contract (`67` paths / `89` operations), staging contract, Ruff, Gitleaks, frontend checks, Playwright E2E (EN check-in/complete, AR RTL no-show, retry, `409` recovery), and independent defensive review all pass.
