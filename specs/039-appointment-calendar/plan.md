# Appointment calendar and booking history implementation plan

Extend P4.08's bounded listing path with indexed filters and add a dedicated N+1-free calendar projection endpoint `GET /v1/appointment_calendar` sharing `BookingAuthority`, `SignedCursorCodec`, and pure domain range validation.

## Layer boundaries

- **Domain** (`apps/booking/domain/calendar.py`): pure Python `MAX_CALENDAR_RANGE = timedelta(days=31)`, `validate_calendar_range(starts_from, starts_to)`, and `format_local_instant(instant, time_zone)`. Zero Django/DB imports.
- **Persistence** (`apps/booking/models.py`, `apps/booking/migrations/0007_appointment_calendar_indexes.py`): add composite B-tree indexes `(workspace, starts_at, id)` (`booking_appt_ws_starts_idx`) and `(workspace, customer, created_at, id)` (`booking_appt_ws_cust_idx`).
- **Application** (`apps/booking/application/calendar.py`, `apps/booking/application/decisions.py`):
  - Extend `DecisionService.list_appointments` with optional `provider_id`, `location_id`, `service_id`, `customer_id`, `starts_from`, `starts_to` filters (validating paired range via `validate_calendar_range`).
  - Add `CalendarService(authority)` in `apps/booking/application/calendar.py` with `calendar(actor, workspace_id, *, starts_from, starts_to, status=None, provider_id=None, location_id=None, service_id=None, customer_id=None, limit=25, cursor=None)`:
    - Authorizes `READ_APPOINTMENTS` and `APPOINTMENT_BOOKING`.
    - Validates paired range (`<= 31 days`) and optional `status`.
    - Queries `Appointment.objects.filter(workspace_id=workspace_id, starts_at__gte=starts_from, starts_at__lt=starts_to).select_related("service", "provider", "location", "customer")` with keyset pagination ordered by `("starts_at", "id")` via `SignedCursorCodec("booking.appointment_calendar.cursor")`.
    - Projects each row to a safe calendar item with localized names and DST-accurate `local_starts_at` / `local_ends_at`.
- **API & Transport** (`apps/booking/api/reservation_views.py`, `apps/booking/api/urls.py`, `apps/booking/bootstrap.py`, `apps/identity/api/session_transport.py`):
  - Extend `_parse_list_query` and `_appointment_page_link` in `apps/booking/api/reservation_views.py` for the new optional filters on `GET /v1/appointments`.
  - Add `calendar_endpoint` (`GET /v1/appointment_calendar`) in `apps/booking/api/reservation_views.py` and wire it in `apps/booking/api/urls.py` + `calendar_service()` in `apps/booking/bootstrap.py`.
  - Add `"/v1/appointment_calendar"` to `is_catalog_path` in `apps/identity/api/session_transport.py`.
- **OpenAPI & Staging** (`modora/api/openapi.py`, `deploy/staging/nginx.conf`, `tests/test_openapi_contract.py`, `tests/test_staging_contract.py`): publish `AppointmentCalendarItem`, `AppointmentCalendarPage`, `GET /v1/appointment_calendar`, and optional filter params on `GET /v1/appointments` (`68` paths / `90` ops); add `appointment_calendar` to staging nginx regex.
- **Frontend** (`frontend/src/workspaces/appointmentCalendarApi.ts`, `frontend/src/workspaces/WorkspaceAppointmentCalendar.tsx`, `frontend/src/workspaces/WorkspacePage.tsx`, `frontend/tests/workspace-appointment-calendar.spec.ts`): bilingual EN/AR RTL/LTR calendar & booking history panel with range/status filters, pagination, and authority-loss concealment.

[Data model](data-model.md) · [HTTP contract](contracts/appointment-calendar.md) · [Tasks](tasks.md)
