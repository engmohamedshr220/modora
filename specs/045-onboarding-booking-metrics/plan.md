# Implementation Plan: P5.05 — Onboarding & First Completed Booking Metrics

## Layer Boundaries

- **Domain** (`apps/booking/domain/metrics.py`): Pure Python (stdlib only). Defines milestone dataclasses, `compute_duration_seconds`, and `build_onboarding_metrics_summary` producing a deterministic, zero-PII dictionary.
- **Application** (`apps/booking/application/metrics.py`): `OnboardingMetricsService` performs authorization via `BookingAuthority` and runs strictly workspace-scoped aggregate queries (`Min`, `Count`) across `Workspace`, `ProfessionalProfile`, and `Appointment` without loading individual rows or PII.
- **API** (`apps/booking/api/metrics_views.py`): `GET /v1/workspace_metrics` handler handling session + `Modora-Workspace` or scoped Bearer auth, mapping errors to RFC 9457 problems, and setting `Cache-Control: no-store` and `Modora-Request-Id`.
- **Tests** (`apps/booking/tests/test_metrics.py`): Domain unit tests, privacy/no-PII key assertions, and API permission/error tests.

## Wiring (Deferred to Integration)

Register `path("workspace_metrics", workspace_metrics_endpoint)` in `apps/booking/api/urls.py` and document the route in `modora/api/openapi.py`.
