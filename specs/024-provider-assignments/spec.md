# Feature Specification: Provider Assignments (P3.04)

**Feature Branch**: `feat/workspaces`  
**Created**: 2026-12-23  
**Status**: In Progress  
**Input**: P3.04 — Assign providers to services and locations (`/v1/providers`, `/v1/providers/{id}`, `/v1/provider_assignments`, `/v1/provider_assignments/{id}`).

## User Scenarios & Testing

### User Story 1 - Create and Manage Providers (Priority: P1)

A signed-in workspace owner (or `catalog:read`/`catalog:write` Bearer credential) creates providers with bilingual `display_name`, optional `membership_id` (or `link_current_member: true` for session callers to link themselves), and `is_active` flag. Providers support cursor-paginated listing, `GET /v1/providers/{id}`, and `PATCH /v1/providers/{id}` with `If-Match` concurrency control and `provider.created`/`provider.updated` events.

### User Story 2 - Assign and Unassign Providers to Services & Locations (Priority: P1)

The owner assigns a provider to a `(service, location)` pair via `POST /v1/provider_assignments`, lists assignments via `GET /v1/provider_assignments` with optional filters (`provider_id`, `service_id`, `location_id`), and unassigns via `DELETE /v1/provider_assignments/{id}` (`204 No Content`).

**Acceptance Scenarios**:
1. **Given** provider, service, and location all in the same workspace, **When** `POST /v1/provider_assignments` is called, **Then** `201 Created` is returned and `provider.assigned` is recorded.
2. **Given** an existing `(workspace, provider, service, location)` assignment, **When** `POST /v1/provider_assignments` is called again without matching `Idempotency-Key`, **Then** `409 conflict` is returned.
3. **Given** any `provider_id`, `service_id`, or `location_id` belonging to another workspace or nonexistent, **When** `POST /v1/provider_assignments` is called, **Then** `404 not_found` is returned (Invariant I3).
4. **Given** an existing assignment, **When** `DELETE /v1/provider_assignments/{id}` is called, **Then** `204 No Content` is returned and `provider.unassigned` is recorded.

## Requirements

- **FR-001**: `Provider` belongs to `Workspace`, with optional `membership_id` (`UUIDField`, unique per workspace when non-null), required bilingual `display_name`, `is_active` (default `True`), `version` (starts at `1`).
- **FR-002**: `ProviderAssignment` links `(workspace, provider, service, location)` with a unique constraint on `(workspace, provider, service, location)`.
- **FR-003**: Invariant I3 — all cross-entity references (`membership_id`, `provider_id`, `service_id`, `location_id`) are validated to belong to the caller's `workspace_id`; cross-tenant lookups return `404 not_found`.
- **FR-004**: Invariant I12 — zero clinical or medical fields.
- **FR-005**: Dual-channel auth + fail-closed Redis rate limiting + `Idempotency-Key` on `POST`/`PATCH` + `ETag`/`If-Match` on `PATCH /v1/providers/{id}`.
