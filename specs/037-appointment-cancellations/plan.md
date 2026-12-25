# Appointment cancellation implementation plan

Reuse P4.08's dual-channel action pattern and P4.09's public ownership proof and `public_change_allowed` cutoff guard. Zero database migrations are required.

## Layer boundaries

- **Domain** (`apps/booking/domain/cancellations.py`): pure Python `validate_cancellation_eligibility(status, starts_at, approval_expires_at, now, *, public=False, cutoff_minutes=None)` reusing `public_change_allowed` from `apps/booking/domain/policies.py` and `validate_public_reschedule_identity` (or shared `validate_public_management_identity`) for guest/account proof shape. Zero Django/DB imports.
- **Application** (`apps/booking/application/cancellations.py`):
  - `CancellationService` (private channel): `cancel(actor, workspace_id, appointment_id, request_id, *, idempotency_key=None)` with lock order `User -> Workspace -> ApiCredential -> IdempotencyRecord -> Appointment -> Event`.
  - `PublicCancellationService` (public channel): `cancel(slug, source, session_token, appointment_id, command, request_id, key)` with lock order `User (account mode) -> Workspace -> Appointment -> IdempotencyRecord -> Event`, verifying ownership proof BEFORE idempotency replay.
  - Records `appointment.cancelled` with `previous_status` inside the same transaction.
- **Integrations allowlist** (`apps/integrations/domain/webhooks.py`): add `"appointment.cancelled"` to `ALLOWED_EVENT_TYPES`.
- **API & Transport** (`apps/booking/api/reservation_views.py`, `apps/booking/api/public_views.py`, `apps/booking/api/urls.py`, `apps/identity/api/session_transport.py`):
  - Add `cancel_endpoint` (`POST /v1/appointments/{id}/cancel`) and `public_cancel_endpoint` (`POST /v1/public/profiles/{slug}/appointments/{id}/cancel`).
  - Update `is_public_booking_path(path)` in `apps/identity/api/session_transport.py` to match both `reschedule` and `cancel` as the 8th segment.
- **Wiring** (`apps/booking/bootstrap.py`): expose `cancellation_service()` and `public_cancellation_service()`.
- **OpenAPI & Staging** (`modora/api/openapi.py`, `deploy/staging/nginx.conf`, `tests/test_openapi_contract.py`, `tests/test_staging_contract.py`): publish both cancel paths (`64` paths / `86` ops) and extend the staging nginx public-profile regex to allow `/(reschedule|cancel)`.
- **Frontend** (`frontend/src/workspaces/appointmentDecisionsApi.ts`, `frontend/src/workspaces/WorkspaceAppointmentRequests.tsx`, `frontend/src/public/publicBookingApi.ts`, `frontend/src/public/PublicAppointmentBooking.tsx`, `frontend/tests/workspace-appointment-cancellations.spec.ts`): bilingual EN/AR RTL/LTR cancel controls in dashboard and public profile with per-intent UUID4 `Idempotency-Key` retry and `409` refresh recovery.

[Data model](data-model.md) · [HTTP contract](contracts/appointment-cancellations.md) · [Tasks](tasks.md)
