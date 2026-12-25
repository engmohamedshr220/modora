# Reschedule an appointment without losing the original slot on failure

**Branch** `feat/appointments`  
**Milestone** P4.09  
**Status** Ready for implementation

## User stories

1. An authorized workspace operator (dashboard session or `appointments:write` API credential) reschedules an upcoming `requested` or `confirmed` appointment to a new available offset-bearing time. The appointment updates in place, immediately releasing the old buffered slot and occupying the new buffered slot.
2. When the target time is unavailable, outside effective working hours, taken by a concurrent reservation, or fails during event persistence, the reschedule fails cleanly and the original appointment interval remains untouched and occupied.
3. Rescheduling an appointment to a time that overlaps its own previous buffered interval (for example shifting a 30-minute slot forward by 15 minutes) succeeds when no other active appointment conflicts.
4. A public visitor with an eligible upcoming booking (authenticated via their verified platform session matching `booked_by_account`, or via their private 64-hex guest management code) can reschedule within the workspace's configured `public_change_cutoff_minutes` window. Attempts past the cutoff fail with `409 invalid_state_transition`; wrong proof or cross-tenant IDs return `404 not_found` without revealing existence.
5. Repeating a reschedule with the same `Idempotency-Key` and canonical inputs after a lost response returns the original `200` response with `Idempotent-Replayed: true` and emits no duplicate `appointment.rescheduled` event.

## Requirements

- **FR-001** Provide `POST /v1/appointments/{id}/reschedule` for session callers (`appointments:write`, CSRF + same-origin, `Modora-Workspace`) and Bearer credentials (`appointments:write`), requiring the `appointment_booking` entitlement and accepting `{"starts_at": "<offset-aware RFC3339>"}` with optional `Idempotency-Key`.
- **FR-002** Provide `POST /v1/public/profiles/{slug}/appointments/{id}/reschedule` for published, entitled, public-booking-enabled workspaces with CSRF + same-origin, canonical UUID4 `Idempotency-Key`, shared write rate limiting, `Cache-Control: no-store`, and caller proof (verified session matching `booked_by_account_id` OR constant-time digest match on `management_code`). Reject `Authorization` and `Modora-Workspace` headers.
- **FR-003** Enforce pure domain rescheduling rules under the workspace lock: only `confirmed` (`now < starts_at`) and unexpired `requested` (`approval_expires_at is not None and now < approval_expires_at and now < starts_at`) appointments are eligible. Public rescheduling additionally requires `public_change_allowed(now, starts_at, policy["public_change_cutoff_minutes"])`. Ineligible state or passed cutoff returns `409 invalid_state_transition`.
- **FR-004** Validate `starts_at` as a future offset-aware instant on the location's 15-minute local grid, distinct from the current `starts_at`. Check availability excluding the appointment's own row (`exclude_appointment_id=appointment.pk`) against current effective working hours, breaks, holidays, exceptions, and all other active appointments.
- **FR-005** Update `starts_at`, `ends_at`, `occupied_start`, `occupied_end`, `time_zone`, `approval_expires_at` (`min(approval_expires_at, new_starts_at)` when `requested`, unchanged when `confirmed`), `version += 1`, and monotonic `updated_at` in place inside one atomic transaction alongside `appointment.rescheduled`. Any failure rolls back so the original slot is never lost.
- **FR-006** Add `"appointment.rescheduled"` to `ALLOWED_EVENT_TYPES` in `apps/integrations/domain/webhooks.py`. Include `previous_starts_at`, `previous_ends_at`, `starts_at`, `ends_at`, `status`, `version`, and `updated_at` in the allowlisted non-PII event payload.
- **FR-007** Add accessible bilingual (EN/AR, RTL/LTR) reschedule controls in the workspace dashboard and public profile page using live availability queries, per-intent UUID4 `Idempotency-Key` retry recovery, `409` conflict recovery preserving the original booking, and zero guest-code leakage into URLs or web storage.

## Acceptance criteria

- **SC-001** Session, Bearer, public guest, and public account callers reschedule eligible appointments, including self-overlapping shifts, and observe the old slot released and the new slot occupied in availability.
- **SC-002** Automated PostgreSQL tests verify original-slot preservation on conflict, closed schedule, invalid prior state, expired `requested`, passed public cutoff, wrong guest code / wrong account (`404`), cross-tenant (`404`), missing entitlement (`403`), idempotent replay/reuse/revoked-caller denial, `approval_expires_at` clamping when moved earlier (and non-extension when moved later), webhook allowlist, and rollback on event failure.
- **SC-003** Real PostgreSQL `TransactionTestCase` concurrency tests prove that racing a reschedule against a new reservation for the target slot yields `[200, 409]` or `[201, 409]`, and when the reschedule loses it retains its exact original interval and emits zero `appointment.rescheduled` events.
- **SC-004** OpenAPI contract (`62` paths / `84` operations), staging nginx/contract tests, Ruff, Gitleaks, frontend checks, Playwright E2E (dashboard + public EN/AR RTL reschedule, retry, conflict preservation), and independent defensive review all pass.
