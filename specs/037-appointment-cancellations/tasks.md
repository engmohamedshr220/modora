# Appointment cancellation tasks (P4.10)

Execute tasks strictly in dependency order after P4.09 is in place. Preserve Modora's DDD layer boundaries (`domain/` pure Python, `application/` use cases & transactions, `api/` transport only, `bootstrap.py` wiring). No database migrations are required.

## Phase 1 — Pure domain rules and webhook allowlist

- [ ] **T001 [P]** Add pure domain cancellation eligibility rules in `apps/booking/domain/cancellations.py` and allowlist `"appointment.cancelled"` in `apps/integrations/domain/webhooks.py`:
  - Implement `validate_cancellation_eligibility(status, starts_at, approval_expires_at, now, *, public=False, cutoff_minutes=None)`:
    - Eligible ONLY when `status == "confirmed"` and `now < starts_at` (plus `public_change_allowed(now, starts_at, cutoff_minutes)` when `public=True`), OR `status == "requested"` and `approval_expires_at is not None and now < approval_expires_at and now < starts_at` (plus `public_change_allowed(...)` when `public=True`).
    - Otherwise raise `ValueError("invalid_state_transition")`.
  - Reuse `validate_public_reschedule_identity` (from `apps/booking/domain/rescheduling.py`) or expose a shared pure helper for `(identity, management_code)` validation.
  - Add `"appointment.cancelled"` to `ALLOWED_EVENT_TYPES` in `apps/integrations/domain/webhooks.py`.
  - **Completion check:** `uv run python -c "import apps.booking.domain.cancellations"` succeeds with zero Django imports.

## Phase 2 — Application services and wiring (depends on T001)

- [ ] **T002** Implement `CancellationService` and `PublicCancellationService` in `apps/booking/application/cancellations.py` and wire them in `apps/booking/bootstrap.py`:
  - Shared `_apply_cancel(appointment, request_id, *, actor_type, actor_id, public=False, policy=None)`:
    1. `now = timezone.now()`
    2. `previous_status = appointment.status`
    3. Call `validate_cancellation_eligibility(previous_status, appointment.starts_at, appointment.approval_expires_at, now, public=public, cutoff_minutes=policy["public_change_cutoff_minutes"] if policy else None)` (map `ValueError` to `InvalidAppointmentTransition`).
    4. Update `appointment.status = Appointment.Status.CANCELLED`, `appointment.version += 1`, `appointment.updated_at = max(now, appointment.updated_at + timedelta(microseconds=1))`, `appointment.save(update_fields=["status", "version", "updated_at"])`.
    5. Record `appointment.cancelled` event with allowlisted non-PII `data` per `data-model.md` (including `previous_status`).
    6. Return `(200, _public_snapshot(appointment) if public else appointment_snapshot(appointment))`.
  - `CancellationService.cancel(actor, workspace_id, appointment_id, request_id, *, idempotency_key=None)`:
    - Lock order: `User -> Workspace -> ApiCredential -> IdempotencyRecord (if key) -> Appointment (select_for_update) -> Event`, checking `WRITE_APPOINTMENTS` and `APPOINTMENT_BOOKING`.
  - `PublicCancellationService.cancel(slug, source, session_token, appointment_id, command, request_id, key)`:
    - Write admission (`PUBLIC_BOOKING_LIMITS["write"]`), validate identity + UUID4 `key`, pre-check published profile + policy.
    - Inside `transaction.atomic()`: lock `account` (if `account` mode) -> `lock_workspace` -> recheck published profile & policy -> `select_for_update` on `Appointment` -> verify ownership proof (`booked_by_account_id == account.id` or `hmac.compare_digest(guest_digest, appointment.guest_access_digest)`, else `BookingNotFound`) -> `IdempotencyService.run_atomic(..., lambda: _apply_cancel(...))`.
  - Wire `cancellation_service()` and `public_cancellation_service()` in `apps/booking/bootstrap.py`.
  - **Completion check:** Module imports cleanly with zero circular dependencies.

## Phase 3 — API endpoints, transport, OpenAPI, and staging (depends on T002)

- [ ] **T003** Expose both cancel endpoints and update middleware/nginx/OpenAPI/contract tests:
  - In `apps/booking/api/reservation_views.py`: add `@csrf_exempt def cancel_endpoint(request, appointment_id):` enforcing `POST`, dual-channel `appointments:write`, empty query string, empty body, optional `Idempotency-Key`, returning `200` + `ETag` (+ `Idempotent-Replayed: true`).
  - In `apps/booking/api/public_views.py`: add `public_cancel_endpoint(request, slug, appointment_id)` enforcing `POST`, rejecting `Authorization`/`Modora-Workspace`, CSRF + `permitted(request)`, required UUID4 `Idempotency-Key`, JSON body `{"identity", "management_code"?}`, returning `200` (+ `Idempotent-Replayed: true`).
  - In `apps/booking/api/urls.py`: add `path("appointments/<uuid:appointment_id>/cancel", cancel_endpoint)` and `path("public/profiles/<str:slug>/appointments/<uuid:appointment_id>/cancel", public_cancel_endpoint)`.
  - In `apps/identity/api/session_transport.py`: update `is_public_booking_path(path)` to accept `segments[7] in ("reschedule", "cancel")`.
  - In `deploy/staging/nginx.conf`: extend public profile regex to allow `/(reschedule|cancel)`.
  - In `modora/api/openapi.py`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py`: add `PublicCancelRequest`, `POST /v1/appointments/{id}/cancel`, `POST /v1/public/profiles/{slug}/appointments/{id}/cancel` (`64` paths / `86` ops), and update staging regex assertions.
  - **Completion check:** `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

## Phase 4 — Backend PostgreSQL & concurrency tests (depends on T003)

- [ ] **T004** Add comprehensive PostgreSQL API, public proof, rollback, and concurrency tests in `apps/booking/tests/test_cancellations.py`:
  - `TestCase` coverage:
    - Private session & Bearer cancel of `confirmed` and `requested` appointments; verifies immediate slot release in private and public availability (and re-booking succeeds), `version` incremented, `ETag` updated, and `appointment.cancelled` event with `previous_status` and zero PII.
    - One-time cancellation: second cancel with a distinct key returns `409 invalid_state_transition` and emits zero second events; cancelling `declined`/`expired`/already-started/expired-`requested` returns `409`.
    - Public guest & account cancel: valid proof succeeds and releases slot; wrong `management_code` or wrong account returns `404`; signed-out account returns `401`; `Authorization`/`Modora-Workspace`/missing CSRF return `403`; rate limit returns `429`.
    - Public cutoff boundary: `now == starts_at - cutoff` succeeds; `now == starts_at - cutoff + 1µs` returns `409 invalid_state_transition`.
    - Idempotent replay (`200` + `Idempotent-Replayed: true`), reuse on another appointment (`409 idempotency_key_reused`), revoked caller / wrong proof denied on replay (`401`/`404`), and event-failure rollback.
  - `TransactionTestCase` concurrency coverage:
    - Racing two cancellations (or racing cancel vs confirm) on one eligible appointment yields `[200, 409]` (`invalid_state_transition`), one committed state change, and exactly one event.
  - **Completion check:** `bash scripts/verify-backend.sh` passes with all tests green.

## Phase 5 — Bilingual dashboard & public UI + Playwright E2E (parallelizable after T003 contract is fixed)

- [ ] **T005 [P]** Add bilingual cancel controls to dashboard (`frontend/src/workspaces/appointmentDecisionsApi.ts`, `frontend/src/workspaces/WorkspaceAppointmentRequests.tsx`) and public profile (`frontend/src/public/publicBookingApi.ts`, `frontend/src/public/PublicAppointmentBooking.tsx`) + Playwright E2E in `frontend/tests/workspace-appointment-cancellations.spec.ts`:
  - Dashboard: accessible Cancel action per eligible appointment with per-intent UUID4 `Idempotency-Key` retry recovery and `409` refresh recovery.
  - Public profile: accessible Cancel action in the booking management section (guest code or verified session, zero code in URL/web storage).
  - E2E tests: EN dashboard cancel, AR RTL 320px public guest cancel, retry reusing same `Idempotency-Key`, and `409 invalid_state_transition` recovery.
  - **Completion check:** In `frontend/`: `npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes.

## Phase 6 — Final verification, defensive review, and ledger update (depends on T004, T005)

- [ ] **T006** Run full verification gates (`bash scripts/verify-backend.sh`, `uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`, frontend checks, `python3 scripts/verify-staging-local.py`), complete independent defensive review, and record verified evidence in `docs/project-status.md` and `AGENTS.md`.
