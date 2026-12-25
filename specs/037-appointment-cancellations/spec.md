# Cancel an appointment and release availability once

**Branch** `feat/appointments`  
**Milestone** P4.10  
**Status** Ready for implementation

## User stories

1. An authorized workspace operator (dashboard session or `appointments:write` API credential) cancels an upcoming `requested` or `confirmed` appointment. The appointment transitions to `cancelled`, its buffered slot is immediately released for both dashboard and public availability, and one `appointment.cancelled` event is recorded.
2. A public visitor with an eligible upcoming booking (authenticated via verified platform session matching `booked_by_account`, or via private 64-hex guest `management_code`) cancels their booking within the workspace's configured `public_change_cutoff_minutes` window. Attempts past the cutoff fail with `409 invalid_state_transition`; wrong proof or cross-tenant IDs return `404 not_found`.
3. Cancelling an already-cancelled, declined, expired, started, checked-in, completed, or no-show appointment fails with `409 invalid_state_transition` without mutating state or emitting a second event.
4. Concurrent cancellation attempts (or a cancellation racing a confirmation or reschedule) serialize on the workspace lock so availability is released at most once and only one transition commits.
5. Retrying a cancellation with the same `Idempotency-Key` after a lost response returns the original `200` response with `Idempotent-Replayed: true` and emits no duplicate event.

## Requirements

- **FR-001** Provide `POST /v1/appointments/{id}/cancel` for session callers (`appointments:write`, CSRF + same-origin, `Modora-Workspace`) and Bearer credentials (`appointments:write`), requiring the `appointment_booking` entitlement, empty query string and empty body, and optional `Idempotency-Key`.
- **FR-002** Provide `POST /v1/public/profiles/{slug}/appointments/{id}/cancel` for published, entitled, public-booking-enabled workspaces with CSRF + same-origin, canonical UUID4 `Idempotency-Key`, shared write rate limiting, `Cache-Control: no-store`, and caller proof (verified session matching `booked_by_account_id` OR constant-time digest match on `management_code`). Reject `Authorization` and `Modora-Workspace` headers.
- **FR-003** Enforce pure domain cancellation rules under the workspace lock: only `confirmed` (`now < starts_at`) and unexpired `requested` (`approval_expires_at is not None and now < approval_expires_at and now < starts_at`) appointments are eligible. Public cancellation additionally requires `public_change_allowed(now, starts_at, policy["public_change_cutoff_minutes"])`. Ineligible state or passed cutoff returns `409 invalid_state_transition`.
- **FR-004** Transition `status` to `"cancelled"`, increment `version += 1`, advance `updated_at` monotonically, and preserve `approval_expires_at` and interval bounds for history. Because `occupied_appointment_intervals` excludes `cancelled`, availability is released immediately upon commit and cannot be released a second time.
- **FR-005** Add `"appointment.cancelled"` to `ALLOWED_EVENT_TYPES` in `apps/integrations/domain/webhooks.py`. Record one allowlisted non-PII `appointment.cancelled` event with `previous_status` (`"requested"` or `"confirmed"`) inside the same transaction. Rollback on event failure preserves the original active status and emits nothing.
- **FR-006** Enforce public ownership proof BEFORE idempotency replay so an unauthorized caller cannot probe or replay another visitor's cancellation receipt.
- **FR-007** Add accessible bilingual (EN/AR, RTL/LTR) cancel actions in the workspace dashboard and public booking management panel with per-intent UUID4 `Idempotency-Key` retry recovery, `409 invalid_state_transition` refresh recovery, and zero guest-code leakage into URLs or web storage.

## Acceptance criteria

- **SC-001** Session, Bearer, public guest, and public account callers cancel eligible `requested` and `confirmed` appointments, immediately releasing the buffered slot in private and public availability so it can be booked again.
- **SC-002** Automated PostgreSQL tests verify one-time cancellation (second cancel with distinct key returns `409 invalid_state_transition`), exact expiry/start/cutoff boundaries (`starts_at - cutoff` succeeds; `starts_at - cutoff + 1µs` fails `409`), wrong guest code / wrong account (`404`), cross-tenant (`404`), missing entitlement (`403`), CSRF/Origin/header guards (`403`), idempotent replay/reuse/revoked-caller denial, webhook allowlist, and rollback on event failure.
- **SC-003** Real PostgreSQL `TransactionTestCase` concurrency tests prove that racing two cancellations (or racing cancel vs confirm) yields `[200, 409]` (`invalid_state_transition`), one committed state transition, and exactly one event.
- **SC-004** OpenAPI contract (`64` paths / `86` operations), staging nginx/contract tests, Ruff, Gitleaks, frontend checks, Playwright E2E (dashboard + public EN/AR RTL cancel, retry, `409` recovery), and independent defensive review all pass.
