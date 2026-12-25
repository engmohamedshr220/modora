# View appointment calendar and booking history

**Branch** `feat/appointments`  
**Milestone** P4.12  
**Status** Ready for implementation

## User stories

1. An authorized workspace operator (dashboard session or `appointments:read` API credential) views the workspace appointment calendar over a bounded date range (up to 31 days) ordered chronologically by `starts_at`, with each appointment rendered in its location's IANA time zone (offset-bearing local start and end times) alongside localized service, provider, and location names.
2. An operator filters appointments and booking history by `status`, `provider_id`, `location_id`, `service_id`, or `customer_id` (for one customer's booking history) with cursor pagination and bounded page sizes.
3. Invalid or unbounded range queries (missing one bound, `starts_to <= starts_from`, or a span exceeding 31 days) fail fast with `400 validation_error` without scanning the database.
4. Both `GET /v1/appointments` and `GET /v1/appointment_calendar` run in bounded query count (zero N+1 queries) backed by PostgreSQL composite indexes and strict tenant isolation.
5. An operator uses the bilingual (EN/AR, RTL/LTR) calendar and booking history panel in the dashboard at desktop and mobile widths (`320px`) with keyboard-accessible range, filter, and pagination controls.

## Requirements

- **FR-001** Extend `GET /v1/appointments` with optional allowlisted filters: `provider_id`, `location_id`, `service_id`, `customer_id` (each canonical UUID), and paired `starts_from` + `starts_to` (offset-aware RFC 3339, `starts_from < starts_to`, maximum span 31 days). Preserve existing `status`, `limit` (`1..100`, default `25`), and workspace-bound cursor pagination.
- **FR-002** Provide read-only `GET /v1/appointment_calendar` for session callers (`appointments:read`, `Modora-Workspace`) and Bearer credentials (`appointments:read`), requiring `appointment_booking` entitlement, required paired `starts_from` and `starts_to` (max 31 days), optional `status`, `provider_id`, `location_id`, `service_id`, `customer_id`, `limit` (`1..100`, default `25`), and workspace-bound cursor pagination ordered by `(starts_at, id)`.
- **FR-003** Prevent N+1 queries on `GET /v1/appointment_calendar` via `.select_related("service", "provider", "location", "customer")` and add composite PostgreSQL indexes `(workspace, starts_at, id)` and `(workspace, customer, created_at, id)`.
- **FR-004** Project `local_starts_at` and `local_ends_at` in each appointment's `time_zone` (DST-accurate offset-bearing ISO 8601) and expose only safe administrative display fields (`service_name`, `provider_name`, `location_name`, nullable `customer_name`). Never expose `guest_email`, `guest_access_digest`, or `booked_by_account_id`.
- **FR-005** Enforce strict tenant isolation: cross-tenant filter UUIDs return empty pages (`results: []`) without leaking existence; cursors signed for another workspace fail with `400 validation_error`. All responses carry `Cache-Control: no-store` and `Modora-Request-Id`.
- **FR-006** Add an accessible bilingual (EN/AR, RTL/LTR) `WorkspaceAppointmentCalendar` panel in the dashboard with date-range controls (capped at 31 days), status filter, cursor pagination, location-timezone display, and `workspace-authority-lost` concealment.

## Acceptance criteria

- **SC-001** Session and Bearer callers query `GET /v1/appointment_calendar` and filtered `GET /v1/appointments`, paginate cleanly with `next`/`previous`, and receive DST-accurate `local_starts_at`/`local_ends_at` and localized names.
- **SC-002** Automated PostgreSQL tests verify bounded query counts (`assertNumQueries`, zero N+1 across multiple appointments), paired-bound and 31-day span validation (`400`), cross-tenant isolation (empty results + tampered/cross-workspace cursor `400`), missing entitlement (`403`), missing scope (`403`), `Cache-Control: no-store`, and absence of private guest fields.
- **SC-003** OpenAPI contract (`68` paths / `90` operations), staging nginx/contract tests, Ruff, Gitleaks, frontend checks, Playwright E2E (EN calendar + pagination, AR RTL 320px view, status filter, >31-day guard, authority loss), and independent defensive review all pass.
