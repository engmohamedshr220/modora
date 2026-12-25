# Feature Specification: Daily Bookings & Next Actions Dashboard

**Feature Branch**: `feat/daily-bookings-dashboard`
**Created**: 2026-12-25
**Status**: Draft
**Input**: P5.01 — Show daily bookings and next actions for the authorized workspace.

## User Scenarios & Testing

### User Story 1 - View daily bookings summary (Priority: P1)

As a workspace operator, I want to view a single-day summary of appointments (in the workspace's timezone) grouped by status bucket so that I can see today's workload at a glance.

**Acceptance Scenarios**:

1. **Given** an authenticated workspace member with `appointment:read` permission (or scoped Bearer credential with `appointment:read`), **When** they request `GET /v1/appointments/daily_summary?date=YYYY-MM-DD`, **Then** the API returns HTTP `200` with `date`, `time_zone`, `range_start_utc`, `range_end_utc`, `counts` (status buckets), `appointments` (bounded chronological list), and `next_actions`.
2. **Given** no appointments exist for the requested date, **When** they request the daily summary, **Then** the API returns zeroed counts, an empty `appointments` list, and any setup next actions (such as `publish_profile` or `add_availability`).

### User Story 2 - See actionable next-step recommendations (Priority: P1)

As a workspace operator, I want prioritized next actions derived from the day's bookings and workspace readiness so that I can immediately act on pending confirmations, due check-ins, open completions, overdue no-shows, or missing setup.

**Acceptance Scenarios**:

1. **Given** pending `requested` appointments exist for the day, **When** the summary is computed, **Then** a `confirm_pending` action is included with the count.
2. **Given** `confirmed` appointments are starting within the check-in window, **When** the summary is computed, **Then** a `check_in_due` action is included.
3. **Given** `checked_in` appointments exist, **When** the summary is computed, **Then** a `complete_checked_in` action is included.
4. **Given** `confirmed` appointments are past their start/end window without check-in, **When** the summary is computed, **Then** a `mark_no_show` action is included.
5. **Given** the workspace profile is unpublished or no availability is configured, **When** the summary is computed, **Then** `publish_profile` and/or `add_availability` actions are included.

### User Story 3 - Enforce tenant isolation, auth, and bilingual UI (Priority: P1)

**Acceptance Scenarios**:

1. Unauthenticated requests return RFC 9457 `401`; missing `appointment:read` or missing entitlement returns RFC 9457 `403`.
2. Invalid `date` query parameter returns RFC 9457 `400`.
3. Cross-tenant appointments are never leaked into counts or lists.
4. The frontend component renders in English (LTR) and Arabic (RTL) with loading, empty, and error states, and responsive layout from 320px to 1280px.

## Functional Requirements

- **FR-001**: Endpoint `GET /v1/appointments/daily_summary?date=YYYY-MM-DD` (defaulting to today in workspace timezone when omitted).
- **FR-002**: Support session + CSRF + `Modora-Workspace` and scoped Bearer token with `appointment:read`.
- **FR-003**: Return `Cache-Control: no-store` and `Modora-Request-Id`.
- **FR-004**: Bound returned `appointments` list to a maximum of 50 items per day ordered by `(starts_at, id)`.
- **FR-005**: Use `select_related` and DB-side aggregation to prevent N+1 queries.
