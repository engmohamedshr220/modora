# Tasks: P5.01 Daily Bookings & Next Actions Dashboard

- [ ] T001 Create pure domain module `apps/booking/domain/daily_summary.py` with `day_range_utc`, `SummaryCounts`, `NextAction`, and `compute_next_actions`. Check: zero Django/DRF imports; unit tests pass.
- [ ] T002 Create application service `apps/booking/application/daily_summary.py` with `DailySummaryService`, tenant scoping, `appointment:read` authority, `select_related`, and DB-side `aggregate()`. Check: query count is bounded.
- [ ] T003 Create API view `apps/booking/api/daily_summary_views.py` for `GET /v1/appointments/daily_summary?date=YYYY-MM-DD` with RFC 9457 errors, `no-store`, and `Modora-Request-Id`. Check: passes `ruff check`.
- [ ] T004 Add backend tests `apps/booking/tests/test_daily_summary.py` covering domain rules, auth, tenant isolation, invalid date, and N+1 prevention.
- [ ] T005 Create frontend API client `frontend/src/workspaces/dailySummaryApi.ts` and component `frontend/src/workspaces/WorkspaceDailySummary.tsx`. Check: `npx tsc --noEmit`.
- [ ] T006 Add Playwright E2E test `frontend/tests/workspace-daily-summary.spec.ts` covering EN/AR, RTL/LTR, 320px/1280px, empty, and error states.
