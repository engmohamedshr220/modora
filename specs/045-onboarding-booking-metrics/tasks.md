# Tasks: P5.05 — Onboarding & First Completed Booking Metrics

- [x] T001 Create `apps/booking/domain/metrics.py` with pure milestone computation, duration calculation, and deterministic summary shape (zero Django/DRF imports).
- [x] T002 Create `apps/booking/application/metrics.py` with `OnboardingMetricsService` using workspace-scoped aggregate queries.
- [x] T003 Create `apps/booking/api/metrics_views.py` exposing `GET /v1/workspace_metrics` with owner/Bearer auth, RFC 9457 errors, `no-store`, and `Modora-Request-Id`.
- [x] T004 Create `apps/booking/tests/test_metrics.py` covering domain calculations, no-PII guarantees, and API auth/permission behavior.
- [ ] T005 Wire `workspace_metrics` route in `apps/booking/api/urls.py` and OpenAPI spec in `modora/api/openapi.py`.
