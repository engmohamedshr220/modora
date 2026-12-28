# Feature Specification: P5.07 — Solo Appointment End-to-End Scenario

**Feature Branch**: `feat/p5-ops-metrics`
**Status**: Locally verified

## Summary

Verify the complete solo clinic appointment lifecycle across the bilingual web UI, the external `/v1` API, and signed outbound webhooks.

## End-to-End Flow

1. Owner registers/signs in, provisions a workspace, configures onboarding, and publishes the public profile.
2. Client or guest submits an appointment via the public booking page or external `/v1` API.
3. Operator views daily bookings (`GET /v1/appointments/daily_summary`), confirms/declines, checks in, and completes the appointment.
4. External webhook endpoint receives signed delivery events for booking lifecycle transitions with valid HMAC signature and idempotency key.
5. Onboarding & booking funnel metrics (`GET /v1/workspace_metrics`) reflect `first_appointment_created` and `first_appointment_completed` with zero PII.

## Execution Status

- **Static / route-mocked checks:** Implemented and runnable locally.
- **Live PostgreSQL + Redis + Celery + signed webhook E2E:** Passed. See the [P5.07 execution results](../../docs/p4-p8-verification-report.md#p507-solo-appointment-acceptance).
