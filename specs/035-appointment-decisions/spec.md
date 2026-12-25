# Confirm or decline eligible appointment requests

**Branch** `feat/appointments`  
**Milestone** P4.08  
**Status** Ready for implementation

## User stories

1. An authorized workspace operator opens pending appointment requests in English or Arabic, sees each request's scheduled local time, time zone, and approval deadline, and confirms an eligible request before its deadline. Once confirmed, the appointment remains occupied even after its original approval deadline passes.
2. An authorized workspace operator declines an eligible pending request. The appointment moves to `declined`, its buffered time slot is immediately released for both dashboard and public availability, and the same slot can be reserved again.
3. An external client with an active `appointments:write` API credential confirms or declines an eligible request through the same `/v1/appointments/{id}/confirm` and `/v1/appointments/{id}/decline` operations and receives signed `appointment.confirmed` or `appointment.declined` webhook events.
4. When a request has already passed its approval deadline, or has already been confirmed, declined, or otherwise transitioned, any confirm or decline attempt fails with `409 invalid_state_transition` without mutating state or emitting an event.
5. After a lost response on a confirm or decline request that supplied an `Idempotency-Key`, retrying the exact same operation with the same key returns the original `200` response with `Idempotent-Replayed: true` and emits no duplicate event.

## Requirements

- **FR-001** Provide cursor-paginated listing `GET /v1/appointments` (default `limit=25`, max `100`, optional `status` filter) scoped strictly to the authorized workspace for session callers (`appointments:read`) and Bearer credentials (`appointments:read`), requiring the `appointment_booking` entitlement.
- **FR-002** Provide explicit state-transition actions `POST /v1/appointments/{id}/confirm` and `POST /v1/appointments/{id}/decline` for session callers (`appointments:write`, CSRF + same-origin) and Bearer credentials (`appointments:write`), requiring the `appointment_booking` entitlement. Never allow `status` updates via `PATCH`.
- **FR-003** Enforce pure domain transition rules under the workspace lock: only an appointment in `status="requested"` with `approval_expires_at is not None` and `now < approval_expires_at` (strictly before the deadline) is eligible for `confirm` (`requested -> confirmed`) or `decline` (`requested -> declined`). Any other status or `now >= approval_expires_at` fails with `409 invalid_state_transition` and makes no write.
- **FR-004** Preserve `approval_expires_at` on the persisted row after transition; increment `version` and advance `updated_at` monotonically. Confirmed appointments continue occupying their buffered interval unconditionally; declined appointments immediately release their buffered interval from both private and public availability.
- **FR-005** Support optional durable caller-scoped `Idempotency-Key` on both `confirm` and `decline`, scoped by `(workspace_id, caller_type, caller_id, operation)`. Exact replays return `200` with `Idempotent-Replayed: true` after rechecking current caller authority and entitlement. Key reuse with a different appointment or route returns `409 idempotency_key_reused`.
- **FR-006** Record one immutable `appointment.confirmed` or `appointment.declined` outbox event in the same database transaction as the state change, using the allowlisted non-PII payload and `previous_status="requested"`. Add both event types to the webhook subscription allowlist. Rollback on event failure leaves no state change and no idempotency record.
- **FR-007** Enforce strict tenant isolation: an appointment ID belonging to another workspace or absent returns `404 not_found` identically with no mutation and no event. Include nullable `approval_expires_at` in the private `Appointment` response schema.
- **FR-008** Add an accessible bilingual (EN/AR, RTL/LTR) pending-requests panel in the workspace dashboard that lists `requested` appointments, supports confirm and decline with per-intent `Idempotency-Key` retry recovery, handles `409 invalid_state_transition` by refreshing the list, and conceals state on lost workspace authority.

## Acceptance criteria

- **SC-001** Session and Bearer callers confirm and decline eligible requests, list paginated requests filtered by `status=requested`, and receive `200` with incremented `version`, updated `ETag`, and `approval_expires_at`.
- **SC-002** Automated PostgreSQL tests verify exact expiry boundary (`approval_expires_at - 1µs` succeeds; `approval_expires_at` returns `409 invalid_state_transition`), post-confirm retention past the original deadline, immediate availability release after decline, cross-tenant `404`, missing entitlement `403 entitlement_required`, invalid prior states `409`, optional `Idempotency-Key` replay/reuse/revoked-caller denial, webhook event allowlist + non-PII payload, and transactional rollback on event failure.
- **SC-003** Real PostgreSQL `TransactionTestCase` concurrency tests prove that racing `confirm` against `decline` (and racing dashboard session vs Bearer credential) produces exactly one `200` winner, one `409 invalid_state_transition` loser, and exactly one committed event.
- **SC-004** OpenAPI contract (`60` paths / `82` operations), staging contract, Ruff, Gitleaks, frontend lint/format/typecheck/build, Playwright E2E (EN confirm, AR RTL decline, retry, `409` recovery), and independent defensive review all pass.
