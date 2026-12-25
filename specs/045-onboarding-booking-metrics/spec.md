# Feature Specification: P5.05 — Onboarding & First Completed Booking Metrics

**Feature Branch**: `feat/p5-ops-metrics`
**Status**: Planned

## Summary

Measure the privacy-safe aggregate workspace onboarding and booking activation funnel without exposing any customer or provider PII.

## Funnel Milestones

- `workspace_created`: UTC timestamp when the workspace was provisioned.
- `onboarding_confirmed`: UTC timestamp when onboarding was confirmed, or `null`.
- `profile_published`: UTC timestamp when the public profile was first published, or `null`.
- `first_appointment_created`: UTC timestamp of the earliest appointment in the workspace, or `null`.
- `first_appointment_completed`: UTC timestamp of the earliest appointment with status `completed`, or `null`.

## Derived Metric

- `time_to_first_completed_booking_seconds`: integer elapsed seconds between `workspace_created` and `first_appointment_completed` (clamped to `>= 0`), or `null` if no completed appointment exists.

## Requirements

- Strictly scoped to a single authorized workspace (`GET /v1/workspace_metrics`).
- Authorized callers: active workspace owner via session cookie + `Modora-Workspace` header, or scoped Bearer credential (`workspace_metrics:read`).
- Responses contain only aggregate timestamps, boolean completion flags, integer counts, and elapsed seconds—zero customer names, emails, phones, addresses, notes, or appointment IDs.
- Errors follow RFC 9457 (`application/problem+json`), with `Cache-Control: no-store` and `Modora-Request-Id`.
