# Appointment decisions implementation plan

Extend `apps/booking` with a pure domain decision module, an application decision & listing service wired through `bootstrap.py`, and thin API adapters on `/v1/appointments`, `/v1/appointments/{id}/confirm`, and `/v1/appointments/{id}/decline`. Reuse `BookingAuthority`, `PostgresLocks`, `IdempotencyService`, `SignedCursorCodec`, and `record_event` without introducing new abstractions or new credential scopes.

## Layer boundaries

- **Domain** (`apps/booking/domain/decisions.py`): pure Python transition rules (`DECISIONS`, `validate_decision`, `next_status_for_decision`, `validate_list_status`). Zero Django, DRF, or DB imports.
- **Persistence** (`apps/booking/models.py`, `apps/booking/migrations/0006_appointment_listing_index.py`): add composite index `(workspace, created_at, id)` for bounded cursor-paginated listing. No column changes required.
- **Application** (`apps/booking/application/decisions.py`, `apps/booking/application/reservations.py`):
  - Add `approval_expires_at` to `appointment_snapshot` in `apps/booking/application/reservations.py`.
  - Add `DecisionService` in `apps/booking/application/decisions.py` with `list_appointments(actor, workspace_id, *, status=None, limit=25, cursor=None)` and `decide(actor, workspace_id, appointment_id, decision, request_id, *, idempotency_key=None)`.
  - Lock order matches `ReservationService` and `PublicBookingService`: `User` (session) -> `Workspace` (`lock_workspace`) -> `ApiCredential` (if Bearer) -> `IdempotencyRecord` (if key provided) -> `Appointment` (`select_for_update`) -> `Event`.
- **Integrations allowlist** (`apps/integrations/domain/webhooks.py`): add `"appointment.confirmed"` and `"appointment.declined"` to `ALLOWED_EVENT_TYPES`.
- **API** (`apps/booking/api/reservation_views.py`, `apps/booking/api/urls.py`):
  - Extend `reservation_endpoint` to allow `GET /v1/appointments` (cursor-paginated list with optional `status` filter) alongside `POST /v1/appointments` and `GET /v1/appointments/{id}`.
  - Add `decision_endpoint(request, appointment_id, *, decision)` for `POST /v1/appointments/{id}/confirm` and `POST /v1/appointments/{id}/decline`. Reject query params and non-empty bodies. Map `InvalidAppointmentTransition` to `409 invalid_state_transition`.
- **Wiring** (`apps/booking/bootstrap.py`): expose `decision_service()` using `_booking_authority("modora:booking:decisions:v1")`, `PostgresLocks()`, and `IdempotencyService()`.
- **OpenAPI & Staging** (`modora/api/openapi.py`, `tests/test_openapi_contract.py`, `tests/test_staging_contract.py`): publish `GET /v1/appointments`, `POST /v1/appointments/{id}/confirm`, `POST /v1/appointments/{id}/decline`, `AppointmentPage`, and nullable `approval_expires_at` on `Appointment`. Existing `deploy/staging/nginx.conf` regex `^/v1/(...|appointments)(/|$)` already routes all three paths behind reviewer basic auth.
- **Frontend** (`frontend/src/workspaces/appointmentDecisionsApi.ts`, `frontend/src/workspaces/WorkspaceAppointmentRequests.tsx`, `frontend/src/workspaces/WorkspacePage.tsx`, `frontend/tests/workspace-appointment-decisions.spec.ts`): bilingual EN/AR RTL/LTR pending requests panel with Confirm/Decline buttons, per-intent UUID4 `Idempotency-Key` retry, `409` refresh recovery, and `workspace-authority-lost` dispatch on auth/scope loss.

[Data model](data-model.md) · [HTTP contract](contracts/appointment-decisions.md) · [Tasks](tasks.md)
