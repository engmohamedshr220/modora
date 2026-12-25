# Appointment outcomes tasks (P4.11)

Execute tasks strictly in dependency order after P4.10 is in place. Preserve Modora's DDD layer boundaries (`domain/` pure Python, `application/` use cases & transactions, `api/` transport only, `bootstrap.py` wiring). No database migrations are required.

## Phase 1 — Pure domain rules and webhook allowlist

- [ ] **T001 [P]** Add pure domain transition rules in `apps/booking/domain/outcomes.py` and allowlist the 3 event types in `apps/integrations/domain/webhooks.py`:
  - Define `OUTCOME_ACTIONS = ("check_in", "complete", "no_show")`.
  - Implement `validate_outcome_transition(status: str, starts_at: datetime, now: datetime, action: str) -> str`:
    - `"check_in"`: require `status == "confirmed"`, return `"checked_in"`.
    - `"complete"`: require `status == "checked_in"`, return `"completed"`.
    - `"no_show"`: require `status == "confirmed"` and `now >= starts_at`, return `"no_show"`.
    - Invalid action raises `ValueError("action")`; ineligible status or `now < starts_at` raises `ValueError("invalid_state_transition")`.
  - Add `"appointment.checked_in"`, `"appointment.completed"`, and `"appointment.no_show"` to `ALLOWED_EVENT_TYPES` in `apps/integrations/domain/webhooks.py`.
  - **Completion check:** `uv run python -c "import apps.booking.domain.outcomes"` succeeds with zero Django imports.

## Phase 2 — Application service and wiring (depends on T001)

- [ ] **T002** Implement `OutcomeService` in `apps/booking/application/outcomes.py` and wire `outcome_service()` in `apps/booking/bootstrap.py`:
  - `OutcomeService(authority, locks, idempotency).record_outcome(actor, workspace_id, appointment_id, action, request_id, *, idempotency_key=None)`:
    - Authorize `WRITE_APPOINTMENTS` before lock.
    - Inside `transaction.atomic()`: `self.locks.set_timeout()`, `actor_type, actor_id = self.authority.authorize(..., lock=True)`, `require_module_access(workspace_id, APPOINTMENT_BOOKING)`.
    - `_apply()`: `select_for_update` on `Appointment(workspace_id=workspace_id, pk=appointment_id)` (else `BookingNotFound`), `now = timezone.now()`, `next_status = validate_outcome_transition(...)` (map `ValueError` to `InvalidAppointmentTransition`), update `status`, `version += 1`, `updated_at = max(now, appointment.updated_at + timedelta(microseconds=1))`, record `f"appointment.{next_status}"` event with allowlisted non-PII `data` including `previous_status`, return `(200, appointment_snapshot(appointment))`.
    - When `idempotency_key` is provided: `self.idempotency.run_atomic(IdempotencyScope(workspace_id=workspace_id, caller_type=actor_type, caller_id=actor_id, operation="appointment.outcome", method="POST", route=f"/v1/appointments/{appointment_id}/{action}"), idempotency_key, {"appointment_id": str(appointment_id), "action": action}, _apply)`.
  - Wire `outcome_service()` in `apps/booking/bootstrap.py` with `_booking_authority("modora:booking:outcomes:v1")`, `PostgresLocks()`, `IdempotencyService()`.
  - **Completion check:** Module imports cleanly with zero circular dependencies.

## Phase 3 — API endpoints, OpenAPI, and staging contract (depends on T002)

- [ ] **T003** Expose the 3 endpoints and update OpenAPI & contract tests:
  - In `apps/booking/api/reservation_views.py`: add `@csrf_exempt def outcome_endpoint(request, appointment_id, *, action):` enforcing `POST`, dual-channel `appointments:write`, empty query, empty body (`_reject_empty_body_expected`), optional `Idempotency-Key`, returning `200` + `ETag` (+ `Idempotent-Replayed: true`).
  - In `apps/booking/api/urls.py`: wire `appointments/<uuid:appointment_id>/check_in`, `complete`, and `no_show`.
  - In `modora/api/openapi.py`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py`: add `checkInAppointment`, `completeAppointment`, `markAppointmentNoShow` (`67` paths / `89` ops), and assert staging nginx scheduling regex matches all 3 paths.
  - **Completion check:** `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

## Phase 4 — Backend PostgreSQL & concurrency tests (depends on T003)

- [ ] **T004** Add comprehensive PostgreSQL API, boundary, rollback, and concurrency tests in `apps/booking/tests/test_outcomes.py`:
  - `TestCase` coverage:
    - Session & Bearer `confirmed -> checked_in -> completed` and `confirmed -> no_show` (at/after `starts_at`), verifying `ETag`, `version`, webhook allowlist, and non-PII event payloads with `previous_status`.
    - `no_show` boundary: `now = starts_at - 1µs` returns `409 invalid_state_transition`; `now = starts_at` returns `200`.
    - Invalid transitions (`confirmed -> complete`, `requested -> check_in`, `checked_in -> no_show`, terminal -> any) return `409`.
    - Cross-tenant `404`, disabled entitlement `403`, read-only credential `403`, missing CSRF `403`, idempotent replay (`200` + `Idempotent-Replayed: true`), cross-action key reuse (`409 idempotency_key_reused`), and event-failure rollback.
  - `TransactionTestCase` concurrency coverage:
    - Racing `check_in` vs `no_show` on one `confirmed` appointment (at `now >= starts_at`) yields `[200, 409]` (`invalid_state_transition`) and exactly one committed event.
  - **Completion check:** `bash scripts/verify-backend.sh` passes with all tests green.

## Phase 5 — Bilingual dashboard UI + Playwright E2E (parallelizable after T003 contract is fixed)

- [ ] **T005 [P]** Add status filter tabs (`requested`, `confirmed`, `checked_in`) and bilingual Check in, Complete, and Mark no-show controls in `frontend/src/workspaces/appointmentDecisionsApi.ts` and `frontend/src/workspaces/WorkspaceAppointmentRequests.tsx`, plus Playwright E2E in `frontend/tests/workspace-appointment-outcomes.spec.ts`:
  - Per-intent UUID4 `Idempotency-Key` retry recovery and `409 invalid_state_transition` list refresh.
  - E2E tests covering EN `check_in -> complete`, AR RTL 320px `no_show`, transient-failure retry reusing the same `Idempotency-Key`, and `409` recovery.
  - **Completion check:** In `frontend/`: `npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes.

## Phase 6 — Final verification, defensive review, and ledger update (depends on T004, T005)

- [ ] **T006** Run full verification gates (`bash scripts/verify-backend.sh`, `uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`, frontend checks, `python3 scripts/verify-staging-local.py`), complete independent defensive review, and record verified evidence in `docs/project-status.md` and `AGENTS.md`.
