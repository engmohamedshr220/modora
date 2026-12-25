# Appointment decisions tasks (P4.08)

Execute tasks strictly in dependency order. Every backend task must preserve Modora's DDD layer boundaries (`domain/` pure Python, `application/` use cases & transactions, `api/` transport only, `bootstrap.py` wiring).

## Phase 1 — Domain, persistence, and webhook allowlist

- [ ] **T001 [P]** Add pure domain transition and list-status validation rules in `apps/booking/domain/decisions.py`:
  - Define `DECISIONS = ("confirm", "decline")`, `TARGET_STATUS = {"confirm": "confirmed", "decline": "declined"}`, and `VALID_STATUSES = ("requested", "confirmed", "checked_in", "completed", "no_show", "cancelled", "declined", "expired")`.
  - Implement `validate_decision(status: str, approval_expires_at: datetime | None, now: datetime, decision: str) -> str`:
    - Raise `ValueError("decision")` if `decision not in TARGET_STATUS`.
    - Return `TARGET_STATUS[decision]` ONLY if `status == "requested"` and `approval_expires_at is not None` and `now < approval_expires_at` (strict `<`).
    - Otherwise raise `ValueError("invalid_state_transition")`.
  - Implement `validate_list_status(raw: str | None) -> str | None` returning `None` if `raw is None`, returning `raw` if in `VALID_STATUSES`, else raising `ValueError("status")`.
  - **Completion check:** `uv run python -c "import apps.booking.domain.decisions"` succeeds with zero Django imports.

- [ ] **T002 [P]** Add the listing index on `Appointment` in `apps/booking/models.py` and generate migration `apps/booking/migrations/0006_appointment_listing_index.py`:
  - Add `models.Index(fields=("workspace", "created_at", "id"), name="booking_appt_ws_cursor_idx")` to `Appointment.Meta.indexes`.
  - Add `"appointment.confirmed"` and `"appointment.declined"` to `ALLOWED_EVENT_TYPES` in `apps/integrations/domain/webhooks.py`.
  - **Completion check:** `makemigrations --check --dry-run` passes cleanly against PostgreSQL; `ALLOWED_EVENT_TYPES` contains both new event types.

## Phase 2 — Application services and module wiring (depends on T001, T002)

- [ ] **T003** Update `appointment_snapshot` in `apps/booking/application/reservations.py` and implement `DecisionService` in `apps/booking/application/decisions.py` + wiring in `apps/booking/bootstrap.py`:
  - In `apps/booking/application/reservations.py`: add `"approval_expires_at": _utc_timestamp(appointment.approval_expires_at) if appointment.approval_expires_at else None` to `appointment_snapshot(appointment)`.
  - In `apps/booking/application/decisions.py`:
    - Define `InvalidAppointmentTransition(Exception)` and `InvalidAppointmentCursor(Exception)` and `InvalidAppointmentFilter(Exception)`.
    - Implement `DecisionService(authority, locks, idempotency)` using `@map_booking_dependencies()`:
      - `list_appointments(actor, workspace_id, *, status=None, limit=25, cursor=None)`:
        1. `self.authority.authorize(actor, workspace_id, READ_APPOINTMENTS)`
        2. `require_module_access(workspace_id, APPOINTMENT_BOOKING)`
        3. Validate `status` via `validate_list_status(status)` (map `ValueError` to `InvalidAppointmentFilter`).
        4. Filter `Appointment.objects.filter(workspace_id=workspace_id)` (+ optional `status=status`) and cursor-paginate by `("created_at", "id")` with `SignedCursorCodec("booking.appointments.cursor")` (map invalid cursor to `InvalidAppointmentCursor`). Return `(snapshots, next_cursor, previous_cursor)`.
      - `decide(actor, workspace_id, appointment_id, decision, request_id, *, idempotency_key=None)`:
        1. `self.authority.authorize(actor, workspace_id, WRITE_APPOINTMENTS, write=True)`
        2. Inside `with transaction.atomic():`:
           - `self.locks.set_timeout()`
           - `actor_type, actor_id = self.authority.authorize(actor, workspace_id, WRITE_APPOINTMENTS, write=True, lock=True)`
           - `require_module_access(workspace_id, APPOINTMENT_BOOKING)`
           - Define `_apply()`:
             - Lock row: `appointment = Appointment.objects.select_for_update().filter(workspace_id=workspace_id, pk=appointment_id).first()`. If `None`, raise `BookingNotFound`.
             - `now = timezone.now()`
             - Call `validate_decision(appointment.status, appointment.approval_expires_at, now, decision)` (map `ValueError` to `InvalidAppointmentTransition`).
             - Update `appointment.status = next_status`, `appointment.version += 1`, `appointment.updated_at = max(now, appointment.updated_at + timedelta(microseconds=1))`, `appointment.save(update_fields=["status", "version", "updated_at"])`.
             - Call `record_event(...)` with `event_type=f"appointment.{next_status}"` (`"appointment.confirmed"` or `"appointment.declined"`), `occurred_at=appointment.updated_at`, `request_id=request_id`, `actor_type=actor_type`, `actor_id=actor_id`, and allowlisted non-PII `data` per `data-model.md` (including `previous_status="requested"`, `version=appointment.version`, `updated_at=_utc_timestamp(appointment.updated_at)`).
             - Return `(200, appointment_snapshot(appointment))`.
           - If `idempotency_key is None`: return `IdempotencyOutcome(200, _apply()[1], replayed=False)`.
           - Else: run `self.idempotency.run_atomic(IdempotencyScope(workspace_id=workspace_id, caller_type=actor_type, caller_id=actor_id, operation=f"appointment.{decision}", method="POST", route=f"/v1/appointments/{appointment_id}/{decision}"), idempotency_key, {"appointment_id": str(appointment_id), "decision": decision}, _apply)`.
  - In `apps/booking/bootstrap.py`: add `decision_service()` wired with `_booking_authority("modora:booking:decisions:v1")`, `PostgresLocks()`, and `IdempotencyService()`.
  - **Completion check:** Existing reservation tests still pass (updated if any test asserts exact snapshot keys to include `approval_expires_at`).

## Phase 3 — API endpoints, OpenAPI, and staging contract (depends on T003)

- [ ] **T004** Expose `GET /v1/appointments`, `POST /v1/appointments/{id}/confirm`, and `POST /v1/appointments/{id}/decline` in `apps/booking/api/reservation_views.py` and `apps/booking/api/urls.py`:
  - In `apps/booking/api/reservation_views.py`:
    - Update `reservation_endpoint` so when `appointment_id is None`, `GET` dispatches to `decision_service().list_appointments(...)` (using `parse_pagination` or explicit `limit`/`cursor`/`status` query parsing, rejecting empty-body violations and extra/repeated query params, returning `page_envelope` with `build_page_link`-style query preservation for `status`), while `POST` continues to call `reservation_service().create(...)`.
    - Add `@csrf_exempt def decision_endpoint(request, appointment_id, *, decision):` enforcing `POST`, dual-channel auth (`_authenticate_bearer(..., required_scope="appointments:write")` or `_session_precheck(..., allowed_methods=("POST",))`), empty query string, empty request body (`_reject_empty_body_expected`), optional `Idempotency-Key` header, calling `decision_service().decide(...)`, setting `ETag: "v<version>"` and `Idempotent-Replayed: true` when replayed, and mapping `InvalidAppointmentTransition` to `409 invalid_state_transition` (bilingual EN/AR).
  - In `apps/booking/api/urls.py`: add `path("appointments/<uuid:appointment_id>/confirm", decision_endpoint, {"decision": "confirm"})` and `path("appointments/<uuid:appointment_id>/decline", decision_endpoint, {"decision": "decline"})`.
  - Verify `apps/identity/api/session_transport.py`: `is_catalog_path` already matches `/v1/appointments` and `/v1/appointments/*`, so `Cache-Control: no-store`, `Modora-Request-Id`, `Vary`, and CSRF failure handling apply automatically.
  - **Completion check:** URL routes resolve cleanly; `GET /v1/appointments`, `POST /v1/appointments/{id}/confirm`, and `POST /v1/appointments/{id}/decline` return expected status codes and headers.

- [ ] **T005** Update OpenAPI schema in `modora/api/openapi.py`, contract tests in `tests/test_openapi_contract.py`, and staging contract in `tests/test_staging_contract.py`:
  - In `modora/api/openapi.py`:
    - Add nullable `"approval_expires_at": {"type": ["string", "null"], "format": "date-time"}` to `Appointment` schema (and `required`).
    - Add `AppointmentPage` schema (`next`, `previous`, `results: Appointment[]`).
    - Add `"get"` operation `listAppointments` under `/v1/appointments`.
    - Add `/v1/appointments/{id}/confirm` (`confirmAppointment`) and `/v1/appointments/{id}/decline` (`declineAppointment`) operations with `200` (`ETag`, `Idempotent-Replayed`), `401`, `403`, `404`, `409` (`invalid_state_transition`, `idempotency_key_reused`, `idempotency_in_progress`), and optional `Idempotency-Key` header parameter.
  - In `tests/test_openapi_contract.py`: update `EXPECTED_METHODS` (`/v1/appointments`: `{"get", "post"}`, plus `/v1/appointments/{id}/confirm`: `{"post"}`, `/v1/appointments/{id}/decline`: `{"post"}`), total paths `60`, total ops `82`.
  - In `tests/test_staging_contract.py`: assert `/v1/appointments/{id}/confirm` and `/v1/appointments/{id}/decline` match the staging nginx scheduling regex behind reviewer auth.
  - **Completion check:** `uv run pytest tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

## Phase 4 — Backend PostgreSQL & concurrency tests (depends on T004, T005)

- [ ] **T006** Add comprehensive PostgreSQL API, webhook, rollback, and concurrency tests in `apps/booking/tests/test_decisions.py`:
  - `TestCase` coverage:
    - `GET /v1/appointments` pagination (`limit`, `cursor`, `status=requested`, invalid filter/cursor, cross-tenant isolation, session & Bearer `appointments:read`).
    - `confirm` happy path (session + Bearer `appointments:write`): `requested -> confirmed`, `version=2`, `ETag="v2"`, `appointment.confirmed` event with `previous_status="requested"` and zero PII, remains occupied after `approval_expires_at` passes.
    - `decline` happy path (session + Bearer): `requested -> declined`, `version=2`, `appointment.declined` event, slot immediately reappears in private and public availability and can be booked again.
    - Exact expiry boundary: `now = approval_expires_at - 1µs` succeeds; `now = approval_expires_at` returns `409 invalid_state_transition` with no mutation and no event.
    - Invalid prior states (`confirmed`, `declined`, `cancelled`, `expired`) return `409 invalid_state_transition`.
    - Cross-tenant appointment ID returns `404 not_found`; disabled `appointment_booking` entitlement returns `403 entitlement_required`; credential without `appointments:write` returns `403 permission_denied`; missing CSRF on session POST returns `403 permission_denied`.
    - Optional `Idempotency-Key`: exact replay returns `200` + `Idempotent-Replayed: true` with no second event; key reuse on another appointment or opposite decision returns `409 idempotency_key_reused`; revoked session/credential denied on replay (`401`).
    - Webhook subscription allowlist accepts `appointment.confirmed` and `appointment.declined`.
    - Event persistence failure rolls back appointment status, version, and idempotency record.
  - `TransactionTestCase` concurrency coverage:
    - Simultaneous `confirm` vs `decline` (dashboard session vs Bearer credential) on one eligible `requested` appointment yields `[200, 409]` (`invalid_state_transition`), exactly one committed transition, and exactly one event.
  - **Completion check:** `bash scripts/verify-backend.sh` passes with all new tests green.

## Phase 5 — Bilingual dashboard UI & Playwright E2E (parallelizable after T004 contract is fixed)

- [ ] **T007 [P]** Implement bilingual pending-requests management in `frontend/src/workspaces/appointmentDecisionsApi.ts`, `frontend/src/workspaces/WorkspaceAppointmentRequests.tsx`, and wire into `frontend/src/workspaces/WorkspacePage.tsx`:
  - `appointmentDecisionsApi.ts`: typed `listAppointments(locale, workspaceId, { status, cursor, limit }, signal)` and `decideAppointment(locale, workspaceId, appointmentId, decision, idempotencyKey)` using `csrfToken`, `Modora-Workspace`, `Idempotency-Key`, and strict response validation.
  - `WorkspaceAppointmentRequests.tsx`:
    - Bilingual EN/AR (RTL/LTR) section displaying pending (`status=requested`) appointments with local formatted start/end times (`timeZone: item.time_zone`), approval deadline (`approval_expires_at`), and cursor pagination controls.
    - Accessible **Confirm** and **Decline** buttons per request with in-flight busy state, per-intent UUID4 `Idempotency-Key` preserved across transient `503`/network failures for safe retry, and `409 invalid_state_transition` notice + automatic list refresh.
    - Dispatch `new CustomEvent("workspace-authority-lost")` on `401`/`403 permission_denied`/`404` during load/action so stale workspace state is concealed.
  - `WorkspacePage.tsx`: render `<WorkspaceAppointmentRequests key={"appointment-requests:" + workspace.id + ":" + session.account.email} locale={locale} workspace={workspace.id} />`.
  - Add Playwright E2E tests in `frontend/tests/workspace-appointment-decisions.spec.ts` covering EN confirm, AR RTL 320px decline, transient-failure retry reusing the same `Idempotency-Key`, `409 invalid_state_transition` refresh recovery, and authority-loss concealment.
  - **Completion check:** In `frontend/`: `npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes.

## Phase 6 — Final verification, defensive review, and ledger update (depends on T006, T007)

- [ ] **T008** Run full verification gates (`bash scripts/verify-backend.sh`, `uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`, frontend checks, and `python3 scripts/verify-staging-local.py`), complete independent defensive review, and record verified evidence in `docs/project-status.md` and `AGENTS.md`.
