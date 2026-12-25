# Implementation Plan: P5.01 Daily Bookings & Next Actions Dashboard

## Architecture & Layer Boundaries

- **Domain** (`apps/booking/domain/daily_summary.py`): Pure Python (stdlib only).
  - `day_range_utc(target_date, time_zone)` converts a calendar date in an IANA timezone to half-open `[start_utc, end_utc)`.
  - `SummaryCounts` aggregates counts by booking status bucket (`requested`, `confirmed`, `checked_in`, `completed`, `no_show`, `cancelled`, `declined`, `expired`, `total`).
  - `NextAction` & `compute_next_actions(...)` produce prioritized recommendations: `confirm_pending`, `check_in_due`, `complete_checked_in`, `mark_no_show`, `publish_profile`, `add_availability`.
- **Application** (`apps/booking/application/daily_summary.py`):
  - `DailySummaryService.get_summary(actor, workspace_id, target_date)` enforces tenant scoping, `appointment:read` authority, and `appointment_booking` entitlement.
  - Uses Django ORM `aggregate()` for status bucket counts and `select_related("service", "provider", "location", "customer")` with a hard cap (`MAX_DAILY_APPOINTMENTS = 50`) to prevent N+1 and unbounded memory.
- **API** (`apps/booking/api/daily_summary_views.py`):
  - `daily_summary_endpoint` handles `GET /v1/appointments/daily_summary?date=YYYY-MM-DD`.
  - Reuses existing `_session_precheck`, `_authenticate_bearer`, `profile_problem`, and `problem_response`.
  - Returns `Cache-Control: no-store` and `Modora-Request-Id`.
- **Frontend**:
  - `frontend/src/workspaces/dailySummaryApi.ts`: typed client reusing `requestCatalog`.
  - `frontend/src/workspaces/WorkspaceDailySummary.tsx`: bilingual AR/EN, RTL/LTR component with loading, empty, and error states.
- **Tests**:
  - `apps/booking/tests/test_daily_summary.py`: domain unit tests + API auth/tenant/RBAC/N+1 tests.
  - `frontend/tests/workspace-daily-summary.spec.ts`: Playwright E2E with mocked API routes for EN/AR, RTL/LTR, 320px/1280px, empty and error states.

## Wiring (Deferred to Integration)

The following shared files are intentionally left untouched by this slice and should be wired during integration:
- `apps/booking/api/urls.py`
- `modora/api/openapi.py`
- `frontend/src/workspaces/WorkspacePage.tsx`
- `frontend/src/i18n/messages.ts`
- `docs/project-status.md`
