# Appointment outcomes implementation plan

Reuse P4.08's dual-channel action pattern, `BookingAuthority`, `PostgresLocks`, `IdempotencyService`, and `record_event`. Zero database migrations are required.

## Layer boundaries

- **Domain** (`apps/booking/domain/outcomes.py`): pure Python `OUTCOME_ACTIONS = ("check_in", "complete", "no_show")`, `validate_outcome_transition(status, starts_at, now, action) -> str`. Zero Django/DB imports.
- **Application** (`apps/booking/application/outcomes.py`): `OutcomeService(authority, locks, idempotency)` with `record_outcome(actor, workspace_id, appointment_id, action, request_id, *, idempotency_key=None)` following lock order `User -> Workspace -> ApiCredential -> IdempotencyRecord (if key) -> Appointment (select_for_update) -> Event`.
- **Integrations allowlist** (`apps/integrations/domain/webhooks.py`): add `"appointment.checked_in"`, `"appointment.completed"`, and `"appointment.no_show"` to `ALLOWED_EVENT_TYPES`.
- **API & Wiring** (`apps/booking/api/reservation_views.py`, `apps/booking/api/urls.py`, `apps/booking/bootstrap.py`):
  - Add `outcome_endpoint(request, appointment_id, *, action)` wired to `appointments/<uuid:appointment_id>/check_in`, `complete`, and `no_show`.
  - Expose `outcome_service()` in `apps/booking/bootstrap.py`.
- **OpenAPI & Staging** (`modora/api/openapi.py`, `tests/test_openapi_contract.py`, `tests/test_staging_contract.py`): publish the three POST operations (`67` paths / `89` ops). Existing `deploy/staging/nginx.conf` regex `^/v1/(...|appointments)(/|$)` already routes all three behind reviewer basic auth.
- **Frontend** (`frontend/src/workspaces/appointmentDecisionsApi.ts`, `frontend/src/workspaces/WorkspaceAppointmentRequests.tsx`, `frontend/tests/workspace-appointment-outcomes.spec.ts`): add status filter support (`requested`, `confirmed`, `checked_in`) and bilingual Check in, Complete, and Mark no-show actions with per-intent UUID4 `Idempotency-Key` retry and `409` refresh recovery.

[Data model](data-model.md) · [HTTP contract](contracts/appointment-outcomes.md) · [Tasks](tasks.md)
