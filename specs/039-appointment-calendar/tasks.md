# Appointment calendar and booking history tasks (P4.12)

Execute tasks strictly in dependency order after P4.11 is in place. Preserve Modora's DDD layer boundaries (`domain/` pure Python, `application/` use cases & scoped reads, `api/` transport only, `bootstrap.py` wiring).

## Phase 1 — Pure domain rules and PostgreSQL indexes

- [ ] **T001 [P]** Add pure domain calendar helpers in `apps/booking/domain/calendar.py`:
  - Define `MAX_CALENDAR_RANGE = timedelta(days=31)`.
  - Implement `validate_calendar_range(starts_from: datetime | None, starts_to: datetime | None) -> tuple[datetime | None, datetime | None]`:
    - If both are `None`, return `(None, None)`.
    - If only one is `None`, raise `ValueError("starts_range")`.
    - Require both offset-aware (`utcoffset() is not None`), convert to UTC; if `starts_to <= starts_from` or `starts_to - starts_from > MAX_CALENDAR_RANGE`, raise `ValueError("starts_range")`.
    - Return `(starts_from_utc, starts_to_utc)`.
  - Implement `format_local_instant(instant: datetime, time_zone: str) -> str` returning `instant.astimezone(ZoneInfo(time_zone)).isoformat()`.
  - **Completion check:** `uv run python -c "import apps.booking.domain.calendar"` succeeds with zero Django imports.

- [ ] **T002 [P]** Add calendar & customer history indexes to `apps/booking/models.py` and generate migration `apps/booking/migrations/0007_appointment_calendar_indexes.py`:
  - Add `models.Index(fields=("workspace", "starts_at", "id"), name="booking_appt_ws_starts_idx")` and `models.Index(fields=("workspace", "customer", "created_at", "id"), name="booking_appt_ws_cust_idx")`.
  - **Completion check:** `makemigrations --check --dry-run` passes cleanly against PostgreSQL.

## Phase 2 — Application services and wiring (depends on T001, T002)

- [ ] **T003** Implement `CalendarService` in `apps/booking/application/calendar.py`, extend `DecisionService.list_appointments` in `apps/booking/application/decisions.py`, and wire `calendar_service()` in `apps/booking/bootstrap.py`:
  - Shared filter helper `_apply_appointment_filters(queryset, *, status=None, provider_id=None, location_id=None, service_id=None, customer_id=None, starts_from=None, starts_to=None)` validating `status` and paired range.
  - `CalendarService(authority).calendar(...)`:
    - Authorize `READ_APPOINTMENTS` and `APPOINTMENT_BOOKING`.
    - Require non-null `starts_from` and `starts_to` validated via `validate_calendar_range` (raise `InvalidCalendarQuery` on `ValueError`).
    - Query `Appointment.objects.filter(workspace_id=workspace_id).select_related("service", "provider", "location", "customer")` with keyset pagination on `("starts_at", "id")` via `SignedCursorCodec("booking.appointment_calendar.cursor")`.
    - Project each row to `AppointmentCalendarItem` (localized names, nullable `customer_name`, `local_starts_at`, `local_ends_at`, zero private guest/contact PII).
  - Extend `DecisionService.list_appointments` with optional `provider_id`, `location_id`, `service_id`, `customer_id`, `starts_from`, `starts_to`.
  - Wire `calendar_service()` in `apps/booking/bootstrap.py` with `_booking_authority("modora:booking:calendar:v1")`.
  - **Completion check:** Module imports cleanly; zero circular imports.

## Phase 3 — API endpoints, transport, OpenAPI, and staging (depends on T003)

- [ ] **T004** Expose `GET /v1/appointment_calendar` and extended `GET /v1/appointments` filters, plus transport/nginx/OpenAPI updates:
  - In `apps/booking/api/reservation_views.py`:
    - Extend `_parse_list_query` and `_appointment_page_link` for `provider_id`, `location_id`, `service_id`, `customer_id`, `starts_from`, `starts_to`.
    - Add `@csrf_exempt def calendar_endpoint(request):` enforcing `GET`, dual-channel `appointments:read`, empty body, required `starts_from`/`starts_to`, optional filters + `limit`/`cursor`, returning `page_envelope` with preserved query parameters in `next`/`previous`.
  - In `apps/booking/api/urls.py`: add `path("appointment_calendar", calendar_endpoint)`.
  - In `apps/identity/api/session_transport.py`: add `"/v1/appointment_calendar"` to `is_catalog_path`.
  - In `deploy/staging/nginx.conf`: add `appointment_calendar` to the scheduling location regex.
  - In `modora/api/openapi.py`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py`: add `AppointmentCalendarItem`, `AppointmentCalendarPage`, `GET /v1/appointment_calendar` (`getAppointmentCalendar`), optional filter query params on `GET /v1/appointments` (`68` paths / `90` ops), and staging regex check.
  - **Completion check:** `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

## Phase 4 — Backend PostgreSQL & N+1 query-count tests (depends on T004)

- [ ] **T005** Add comprehensive PostgreSQL tests in `apps/booking/tests/test_calendar.py`:
  - Calendar chronological ordering by `(starts_at, id)`, DST-accurate `local_starts_at`/`local_ends_at`, cursor pagination (`next` and `previous`), and all filter combinations (`status`, `provider_id`, `location_id`, `service_id`, `customer_id`) on both `/v1/appointment_calendar` and `/v1/appointments`.
  - **N+1 regression test:** create 10+ appointments across distinct providers/services/locations/customers and assert constant query count (`self.assertNumQueries(...)`) regardless of result count.
  - Validation tests: missing bound, unpaired bound, `starts_to <= starts_from`, 32-day span (`400`), cross-workspace/tampered cursor (`400`).
  - Security & privacy tests: cross-tenant isolation (empty results), disabled entitlement (`403`), missing scope (`403`), `Cache-Control: no-store`, zero `guest_email`/`guest_access_digest` in response.
  - **Completion check:** `bash scripts/verify-backend.sh` passes with all tests green.

## Phase 5 — Bilingual dashboard calendar UI + Playwright E2E (parallelizable after T004 contract is fixed)

- [ ] **T006 [P]** Implement bilingual calendar & booking history UI in `frontend/src/workspaces/appointmentCalendarApi.ts`, `frontend/src/workspaces/WorkspaceAppointmentCalendar.tsx`, wire into `frontend/src/workspaces/WorkspacePage.tsx`, and add Playwright E2E in `frontend/tests/workspace-appointment-calendar.spec.ts`:
  - Date-range controls (default 7 days, capped at 31 days with client-side + server error messaging), status filter, `Next`/`Previous` cursor pagination, location-timezone local time display (`<bdi dir="ltr">`), localized names, and `workspace-authority-lost` dispatch on auth/scope loss.
  - E2E tests: EN calendar range & pagination, AR RTL 320px rendering, status filter, >31-day validation, and authority-loss concealment.
  - **Completion check:** In `frontend/`: `npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes.

## Phase 6 — Final verification, defensive review, and ledger update (depends on T005, T006)

- [ ] **T007** Run full verification gates (`bash scripts/verify-backend.sh`, `uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`, frontend checks, `python3 scripts/verify-staging-local.py`), complete independent defensive review, and record verified evidence in `docs/project-status.md` and `AGENTS.md`.
