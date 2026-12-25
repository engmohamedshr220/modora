# Feature Specification: Service Locations Management (P3.02)

**Feature Branch**: `feat/workspaces`  
**Created**: 2026-12-23  
**Status**: In Progress  
**Input**: P3.02 — Configure a service location (`GET /v1/locations`, `POST /v1/locations`, `GET /v1/locations/{id}`, `PATCH /v1/locations/{id}`).

## User Scenarios & Testing

### User Story 1 - Create and List Workspace Locations (Priority: P1)

A signed-in workspace owner (or `catalog:read`/`catalog:write` Bearer credential) creates physical or virtual service locations with bilingual names, IANA time zone, optional address or meeting instructions, and active/public flags. Listing returns cursor-paginated results ordered by `(created_at, id)` with optional `kind`, `is_active`, and `is_public` filters.

**Acceptance Scenarios**:
1. **Given** an owner, **When** `POST /v1/locations` is called with valid `name`, `kind`, and `time_zone`, **Then** `201 Created` is returned with `ETag: "v1"` and `location.created` is recorded.
2. **Given** multiple locations, **When** `GET /v1/locations?limit=2` is called, **Then** `{next, previous, results}` is returned with signed cursor links and optional filters applied.

---

### User Story 2 - Read and Update Location with Optimistic Concurrency (Priority: P1)

Reading `GET /v1/locations/{id}` returns `200 OK` with `ETag: "v<version>"`. Updating `PATCH /v1/locations/{id}` requires `If-Match: "v<version>"`, returns `428 precondition_required` if missing and `412 precondition_failed` if stale, supports optional `Idempotency-Key`, allows clearing `address`/`meeting_instructions` via `null` or `{}`, and emits `location.updated` only on actual changes.

**Acceptance Scenarios**:
1. **Given** an existing location at `version=1`, **When** `PATCH /v1/locations/{id}` is called with `If-Match: "v1"`, **Then** `version` increments to `2`, `ETag: "v2"` is returned, and `location.updated` is recorded.
2. **Given** a no-op `PATCH`, **When** fields match existing values, **Then** `version` stays `1` and no event is emitted.
3. **Given** a missing or stale `If-Match`, **Then** `428` or `412` is returned.

---

### User Story 3 - Tenant Isolation & Dual-Channel Access (Priority: P2)

Cross-tenant or non-owner lookups on `GET /v1/locations/{id}` or `PATCH /v1/locations/{id}` return `404 not_found`. Bearer credentials require `catalog:read` for `GET` and `catalog:write` for `POST`/`PATCH`.

## Requirements

- **FR-001**: `Location` belongs to a `Workspace` (`ForeignKey`), with `name` (required bilingual `{ar?, en?}`), `kind` (`"physical"` | `"virtual"`), `time_zone` (validated via `zoneinfo.available_timezones()`), optional `address` and `meeting_instructions` (`{ar?, en?}` or `null`), `is_active` (bool, default `True`), `is_public` (bool, default `True`), `version` (starts at `1`).
- **FR-002**: Dual-channel auth (`Session + CSRF + Modora-Workspace` or `Bearer` with `catalog:read`/`catalog:write`) and fail-closed Redis rate limiting.
- **FR-003**: `location.created` and `location.updated` events emitted inside the same transaction with minimal payload `{object: "location", id, kind, time_zone, is_active, is_public, updated_at}`.
- **FR-004**: Invariant I12 — zero clinical or medical fields.
- **FR-005**: Invariant I3 — strict workspace scoping; cross-tenant/missing IDs return `404 not_found`.
