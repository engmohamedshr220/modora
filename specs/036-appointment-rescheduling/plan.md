# Appointment rescheduling implementation plan

Build directly on P4.04 availability, P4.05/P4.07 workspace locking and idempotency, and P4.08 decision services. Zero database migrations are needed because `Appointment` already stores all required interval, ownership, and version fields.

## Layer boundaries

- **Domain** (`apps/booking/domain/rescheduling.py`): pure Python guards (`validate_reschedule_eligibility`, `rescheduled_approval_deadline`, `validate_public_reschedule_identity`) reusing `public_change_allowed` from `apps/booking/domain/policies.py`. Zero Django/DB imports.
- **Availability self-exclusion** (`apps/booking/application/availability.py`): add optional `exclude_appointment_id=None` to `occupied_appointment_intervals`, `available_slot_for_start`, and `_available_candidates` so an appointment being rescheduled does not conflict with its own previous buffered interval.
- **Application** (`apps/booking/application/rescheduling.py`, `apps/booking/application/reservations.py`):
  - Reuse `normalized_reservation_start`, `reservation_slot(..., exclude_appointment_id=appointment.pk)`, `appointment_snapshot`, and `_public_snapshot`.
  - `RescheduleService` (private channel): `reschedule(actor, workspace_id, appointment_id, starts_at, request_id, *, idempotency_key=None)` with lock order `User -> Workspace -> ApiCredential -> IdempotencyRecord -> Appointment -> Event`.
  - `PublicRescheduleService` (public channel): `reschedule(slug, source, session_token, appointment_id, command, request_id, key)` with lock order `User (account mode) -> Workspace -> Appointment -> IdempotencyRecord -> Event` (verifying ownership proof via `hmac.compare_digest` or `booked_by_account_id == account.id` BEFORE idempotency replay so an unauthorized caller can never probe or replay another visitor's key!).
- **Integrations allowlist** (`apps/integrations/domain/webhooks.py`): add `"appointment.rescheduled"` to `ALLOWED_EVENT_TYPES`.
- **API & Transport** (`apps/booking/api/reservation_views.py`, `apps/booking/api/public_views.py`, `apps/booking/api/urls.py`, `apps/identity/api/session_transport.py`):
  - Add `reschedule_endpoint` (`POST /v1/appointments/{id}/reschedule`) and `public_reschedule_endpoint` (`POST /v1/public/profiles/{slug}/appointments/{id}/reschedule`).
  - Update `is_public_booking_path(path)` in `apps/identity/api/session_transport.py` to include `/v1/public/profiles/<slug>/appointments/<uuid>/reschedule` for `Cache-Control: no-store`, `Modora-Request-Id`, `Vary`, and CSRF failure handling.
- **Wiring** (`apps/booking/bootstrap.py`): expose `reschedule_service()` and `public_reschedule_service()`.
- **OpenAPI & Staging** (`modora/api/openapi.py`, `deploy/staging/nginx.conf`, `tests/test_openapi_contract.py`, `tests/test_staging_contract.py`): publish both reschedule paths and extend the staging nginx public-profile regex.
- **Frontend** (`frontend/src/workspaces/appointmentDecisionsApi.ts`, `frontend/src/workspaces/WorkspaceAppointmentRequests.tsx`, `frontend/src/public/publicBookingApi.ts`, `frontend/src/public/PublicAppointmentBooking.tsx`, `frontend/tests/workspace-appointment-rescheduling.spec.ts`): bilingual EN/AR RTL/LTR dashboard and public reschedule flows with live slot lookup, per-intent `Idempotency-Key` retry, and original-slot preservation on conflict.

[Data model](data-model.md) · [HTTP contract](contracts/appointment-rescheduling.md) · [Tasks](tasks.md)
