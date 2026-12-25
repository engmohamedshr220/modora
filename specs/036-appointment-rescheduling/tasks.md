# Appointment rescheduling tasks (P4.09)

Execute tasks strictly in dependency order after P4.08 is in place. Preserve Modora's DDD layer boundaries (`domain/` pure Python, `application/` use cases & transactions, `api/` transport only, `bootstrap.py` wiring). No database migrations are required.

## Phase 1 — Pure domain rules, self-exclusion availability, and webhook allowlist

- [ ] **T001 [P]** Add pure domain rescheduling rules in `apps/booking/domain/rescheduling.py`:
  - Implement `validate_reschedule_eligibility(status, starts_at, approval_expires_at, now, *, public=False, cutoff_minutes=None)`:
    - If `status == "confirmed"`: require `now < starts_at` (and if `public`, require `public_change_allowed(now, starts_at, cutoff_minutes)`).
    - If `status == "requested"`: require `approval_expires_at is not None and now < approval_expires_at and now < starts_at` (and if `public`, require `public_change_allowed(now, starts_at, cutoff_minutes)`).
    - Otherwise raise `ValueError("invalid_state_transition")`.
  - Implement `rescheduled_approval_deadline(status, approval_expires_at, new_starts_at)`:
    - Return `min(approval_expires_at, new_starts_at)` when `status == "requested"`, else return `approval_expires_at`.
  - Implement `validate_public_reschedule_identity(identity, management_code)`:
    - For `"guest"`, require 64 lowercase ASCII hex characters (`_GUEST_CODE`); for `"account"`, require `management_code is None`; otherwise raise `ValueError("identity" | "management_code")`.
  - Add `"appointment.rescheduled"` to `ALLOWED_EVENT_TYPES` in `apps/integrations/domain/webhooks.py`.
  - **Completion check:** `uv run python -c "import apps.booking.domain.rescheduling"` succeeds with zero Django imports.

- [ ] **T002 [P]** Add optional `exclude_appointment_id=None` to `occupied_appointment_intervals`, `_available_candidates`, and `available_slot_for_start` in `apps/booking/application/availability.py`, and pass it through `reservation_slot` in `apps/booking/application/reservations.py`:
  - In `occupied_appointment_intervals(..., exclude_appointment_id=None)`: if `exclude_appointment_id is not None`, chain `.exclude(pk=exclude_appointment_id)`.
  - Preserve all existing defaults (`exclude_appointment_id=None`) so existing callers are unaffected.
  - **Completion check:** Existing availability and reservation tests pass unchanged.

## Phase 2 — Application services and wiring (depends on T001, T002)

- [ ] **T003** Implement `RescheduleService` and `PublicRescheduleService` in `apps/booking/application/rescheduling.py` and wire them in `apps/booking/bootstrap.py`:
  - Shared helper `_apply_reschedule(workspace_id, appointment, new_starts_at, request_id, *, actor_type, actor_id, public=False, policy=None)`:
    1. `now = timezone.now()`
    2. Call `validate_reschedule_eligibility(appointment.status, appointment.starts_at, appointment.approval_expires_at, now, public=public, cutoff_minutes=policy["public_change_cutoff_minutes"] if policy else None)` (map `ValueError` to `InvalidAppointmentTransition`).
    3. If `new_starts_at == appointment.starts_at`: raise `InvalidReservationStart`.
    4. Re-fetch `offering = get_appointment_offering(workspace_id, appointment.service_id, appointment.provider_id, appointment.location_id, public=public)`. If `offering is None`, raise `BookingNotFound` if `public` else `BookingConflict`.
    5. Compute `slot = reservation_slot(workspace_id, offering, new_starts_at, now, exclude_appointment_id=appointment.pk)`.
    6. Capture `previous_starts_at = appointment.starts_at`, `previous_ends_at = appointment.ends_at`.
    7. Update `appointment.starts_at = slot.start`, `appointment.ends_at = slot.end`, `appointment.occupied_start = slot.occupied_start`, `appointment.occupied_end = slot.occupied_end`, `appointment.time_zone = offering.time_zone`, `appointment.approval_expires_at = rescheduled_approval_deadline(appointment.status, appointment.approval_expires_at, slot.start)`, `appointment.version += 1`, `appointment.updated_at = max(now, appointment.updated_at + timedelta(microseconds=1))`, `appointment.save(update_fields=[...])`.
    8. Record `appointment.rescheduled` event with allowlisted non-PII `data` per `data-model.md`.
    9. Return `(200, _public_snapshot(appointment) if public else appointment_snapshot(appointment))`.
  - `RescheduleService.reschedule(actor, workspace_id, appointment_id, starts_at, request_id, *, idempotency_key=None)`:
    - Authorize `WRITE_APPOINTMENTS` before lock, validate `starts_at = normalized_reservation_start(starts_at)`.
    - Inside `with transaction.atomic():`: `self.locks.set_timeout()`, `actor_type, actor_id = self.authority.authorize(..., lock=True)`, `require_module_access(workspace_id, APPOINTMENT_BOOKING)`, run `_apply_reschedule` (inside `IdempotencyService.run_atomic` when `idempotency_key` is supplied, locking `Appointment` with `select_for_update()`).
  - `PublicRescheduleService.reschedule(slug, source, session_token, appointment_id, command, request_id, key)`:
    - `self._admit("write", source)`, validate `identity`/`management_code`, `validate_public_idempotency_key(key)`, `new_starts_at = normalized_reservation_start(command.starts_at)`.
    - Pre-check `workspace_id = published_profile_workspace_id(slug)` and `_visible_booking_policy(workspace_id)`.
    - Inside `with transaction.atomic():`: `self.locks.set_timeout()`, lock `account` first if `identity == "account"`, `lock_workspace(workspace_id)`, recheck `published_profile_workspace_id(slug) == workspace_id` and `policy = _visible_booking_policy(workspace_id)`.
    - Lock `appointment = Appointment.objects.select_for_update().filter(workspace_id=workspace_id, pk=appointment_id).first()`. If `None`, raise `BookingNotFound`.
    - Verify ownership proof BEFORE idempotency:
      - `account`: require `appointment.booked_by_account_id == account.id`, else raise `BookingNotFound`.
      - `guest`: compute `digest = self.guest_digest(workspace_id, command.management_code)`; require `appointment.booked_by_account_id is None and appointment.guest_access_digest is not None and hmac.compare_digest(digest, appointment.guest_access_digest)`, else raise `BookingNotFound`.
    - Run `self.idempotency.run_atomic(scope, key, payload, lambda: _apply_reschedule(...))`.
  - Wire `reschedule_service()` and `public_reschedule_service()` in `apps/booking/bootstrap.py`.
  - **Completion check:** Service imports cleanly with no circular dependencies.

## Phase 3 — API endpoints, transport, OpenAPI, and staging (depends on T003)

- [ ] **T004** Expose both reschedule endpoints and update middleware/nginx/OpenAPI/contract tests:
  - In `apps/booking/api/reservation_views.py`: add `@csrf_exempt def reschedule_endpoint(request, appointment_id):` supporting dual-channel auth (`appointments:write`), JSON body `{"starts_at": ...}`, optional `Idempotency-Key`, returning `200` + `ETag` (+ `Idempotent-Replayed: true`).
  - In `apps/booking/api/public_views.py`: add `public_reschedule_endpoint(request, slug, appointment_id)` enforcing `POST`, rejecting `Authorization`/`Modora-Workspace`, CSRF + `permitted(request)`, canonical UUID4 `Idempotency-Key`, JSON body `{"starts_at", "identity", "management_code"?}`, returning `200` (+ `Idempotent-Replayed: true`).
  - In `apps/booking/api/urls.py`: add `path("appointments/<uuid:appointment_id>/reschedule", reschedule_endpoint)` and `path("public/profiles/<str:slug>/appointments/<uuid:appointment_id>/reschedule", public_reschedule_endpoint)`.
  - In `apps/identity/api/session_transport.py`: update `is_public_booking_path(path)` to also match 8-segment `/v1/public/profiles/<slug>/appointments/<appointment_id>/reschedule`.
  - In `deploy/staging/nginx.conf`: extend the public profile regex to allow `(/(appointment_booking|appointment_availability|appointments(/[0-9a-f-]{36}/reschedule)?))?$`.
  - In `modora/api/openapi.py` and `tests/test_openapi_contract.py` + `tests/test_staging_contract.py`: add `RescheduleAppointmentRequest`, `PublicRescheduleRequest`, `POST /v1/appointments/{id}/reschedule`, `POST /v1/public/profiles/{slug}/appointments/{id}/reschedule` (62 paths / 84 ops), and update staging proxy assertions.
  - **Completion check:** `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

## Phase 4 — Backend PostgreSQL & concurrency tests (depends on T004)

- [ ] **T005** Add comprehensive PostgreSQL API, public proof, rollback, and concurrency tests in `apps/booking/tests/test_rescheduling.py`:
  - `TestCase` coverage:
    - Private session & Bearer reschedule of `confirmed` and `requested` appointments; verifies old slot released, new slot occupied, `version` incremented, `ETag` updated, and `appointment.rescheduled` event with `previous_starts_at`/`previous_ends_at` and zero PII.
    - Self-overlapping shift (e.g., 30-min slot shifted by 15 min) succeeds when no other appointment overlaps.
    - `requested` appointment moved earlier clamps `approval_expires_at` to `new_starts_at`; moved later preserves original `approval_expires_at` (no deadline extension).
    - Failure preserves original slot intact: conflict with another booking (`409 booking_conflict`), closed schedule (`409 booking_conflict`), invalid/unchanged `starts_at` (`400`), invalid prior status (`declined`/`cancelled`/`expired`/`409 invalid_state_transition`), expired `requested` (`now == approval_expires_at` -> `409`), event persistence failure rollback.
    - Public guest reschedule (valid `management_code` succeeds; wrong `management_code` returns `404`; `Authorization`/`Modora-Workspace` rejected `403`; CSRF enforced `403`; rate limit enforced `429`).
    - Public account reschedule (matching verified session succeeds; different verified account returns `404`; signed-out returns `401`).
    - Public cutoff boundary: `now == starts_at - cutoff` succeeds; `now == starts_at - cutoff + 1µs` returns `409 invalid_state_transition` and preserves original slot.
    - Idempotent replay (`200` + `Idempotent-Replayed: true`), reuse with different `starts_at` (`409 idempotency_key_reused`), revoked caller / wrong proof denied on replay (`401`/`404`).
  - `TransactionTestCase` concurrency coverage:
    - Racing a reschedule to target slot `T2` against a new reservation for `T2` yields one winner and one `409 booking_conflict`; when the reschedule loses, the original appointment retains its exact `T1` interval and emits zero `appointment.rescheduled` events.
  - **Completion check:** `bash scripts/verify-backend.sh` passes with all tests green.

## Phase 5 — Bilingual dashboard & public UI + Playwright E2E (parallelizable after T004 contract is fixed)

- [ ] **T006 [P]** Add bilingual reschedule controls to dashboard (`frontend/src/workspaces/appointmentDecisionsApi.ts`, `frontend/src/workspaces/WorkspaceAppointmentRequests.tsx`) and public profile (`frontend/src/public/publicBookingApi.ts`, `frontend/src/public/PublicAppointmentBooking.tsx`) + Playwright E2E in `frontend/tests/workspace-appointment-rescheduling.spec.ts`:
  - Dashboard: per-appointment reschedule picker querying live `GET /v1/appointment_availability`, submitting `POST /v1/appointments/{id}/reschedule` with per-intent UUID4 `Idempotency-Key`, recovering cleanly on `409 booking_conflict` while keeping the original time visible.
  - Public profile: collapsible/accessible "Reschedule an existing booking" section accepting booking reference + guest management code (or verified session), querying public availability, submitting `POST /v1/public/profiles/{slug}/appointments/{id}/reschedule` with UUID4 `Idempotency-Key`, never storing the management code in URL or web storage.
  - E2E tests: EN dashboard reschedule, AR RTL 320px public guest reschedule, retry with same `Idempotency-Key` without storing management code, and `409 booking_conflict` preserving original slot.
  - **Completion check:** In `frontend/`: `npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes.

## Phase 6 — Final verification, defensive review, and ledger update (depends on T005, T006)

- [ ] **T007** Run full verification gates (`bash scripts/verify-backend.sh`, `uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`, frontend checks, `python3 scripts/verify-staging-local.py`), complete independent defensive review, and record verified evidence in `docs/project-status.md` and `AGENTS.md`.
