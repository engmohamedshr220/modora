# Feature Specification: Professional Profile Management (P3.01)

**Feature Branch**: `feat/workspaces`  
**Created**: 2026-12-23  
**Status**: In Progress  
**Input**: P3.01 — Manage a workspace's professional profile (`GET /v1/profile`, `PATCH /v1/profile`).

## User Scenarios & Testing

### User Story 1 - Owner Reads and Creates Draft Profile (Priority: P1)

A signed-in workspace owner opens the workspace profile section. If no profile exists yet, `GET /v1/profile` returns `404 not_found`. Submitting the initial profile form via `PATCH /v1/profile` (with `slug` and bilingual `display_name`, plus optional `headline` and `bio`) creates a `draft` profile (`version=1`), returns `200 OK` with `ETag: "v1"`, and records a `profile.updated` event.

**Acceptance Scenarios**:
1. **Given** an owner with no profile yet, **When** `GET /v1/profile` is called, **Then** `404 not_found` is returned.
2. **Given** an owner with no profile yet, **When** `PATCH /v1/profile` is called with valid `slug` and `display_name` (and absent or `*` `If-Match`), **Then** a `draft` profile is created with `version=1`, `published_at=null`, `ETag: "v1"`, and a `profile.updated` event is recorded.

---

### User Story 2 - Optimistic Concurrency, Slug Uniqueness, and Idempotency (Priority: P1)

When updating an existing profile, the caller supplies `If-Match: "v<version>"` and optionally `Idempotency-Key`. Stale tags return `412 precondition_failed`, missing `If-Match` on an existing profile returns `428 precondition_required`, and duplicate slugs across workspaces return `409 conflict`. `status` and `published_at` are never writable via `PATCH`.

**Acceptance Scenarios**:
1. **Given** an existing profile at `version=1`, **When** `PATCH /v1/profile` is called with `If-Match: "v1"` and new `headline`, **Then** `version` increments to `2`, `ETag: "v2"` is returned, and `profile.updated` is recorded.
2. **Given** an existing profile at `version=2`, **When** `PATCH /v1/profile` is called with `If-Match: "v1"`, **Then** `412 precondition_failed` is returned and no data or event is written.
3. **Given** another workspace already owns `slug="dr-layla"`, **When** `PATCH /v1/profile` attempts to claim `"dr-layla"`, **Then** `409 conflict` is returned.
4. **Given** a `PATCH /v1/profile` with `status: "published"`, **Then** `400 validation_error` is returned.

---

### User Story 3 - Dual-Channel API Credential Access & Tenant Isolation (Priority: P2)

External integrations using a Bearer workspace credential with `catalog:read` / `catalog:write` scopes can read and update the credential's workspace profile. Cross-tenant requests or non-owner memberships return `404 not_found`.

**Acceptance Scenarios**:
1. **Given** a Bearer token with `catalog:read`, **When** `GET /v1/profile` is called, **Then** the credential's workspace profile is returned.
2. **Given** a Bearer token with only `catalog:read`, **When** `PATCH /v1/profile` is called, **Then** `403 permission_denied` is returned.
3. **Given** a signed-in user without active owner membership in the target workspace, **When** `GET` or `PATCH /v1/profile` is called, **Then** `404 not_found` is returned.

## Requirements

- **FR-001**: `GET /v1/profile` and `PATCH /v1/profile` support both Session + `Modora-Workspace` (+ CSRF on PATCH) and Bearer `catalog:read` / `catalog:write` credentials.
- **FR-002**: `slug` must be 3–64 characters, lowercase `[a-z0-9-]`, with no leading, trailing, or consecutive hyphens, and globally unique.
- **FR-003**: `display_name` requires at least one non-empty `ar` or `en` string (max 120 chars each). `headline` (max 200 chars each) and `bio` (max 2000 chars each) are optional `{ar?, en?}` dicts.
- **FR-004**: `status` (`draft` | `published`) and `published_at` are server-managed and never writable via `PATCH`.
- **FR-005**: Every create or non-noop update emits `profile.updated` inside the same database transaction via `apps.integrations.application.events.record_event`.
- **FR-006**: Redis rate limiting is enforced fail-closed (`503 service_unavailable` on Redis failure, `429 rate_limited` on exhaustion).
- **FR-007**: Invariant I12 — zero clinical or medical fields anywhere in schema, API, or events.
- **FR-008**: Invariant I3 — all reads and writes are strictly scoped to the authorized `workspace_id`; cross-tenant lookups return `404 not_found`.
