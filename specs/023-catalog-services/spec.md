# Feature Specification: Catalog Services (P3.03)

**Feature Branch**: `feat/workspaces`  
**Created**: 2026-12-23  
**Status**: In Progress  
**Input**: P3.03 — Define services, price and duration (`GET /v1/services`, `POST /v1/services`, `GET /v1/services/{id}`, `PATCH /v1/services/{id}`).

## User Scenarios & Testing

### User Story 1 - Create and List Catalog Services with Entitlement Capacity (Priority: P1)

A signed-in workspace owner (or `catalog:read`/`catalog:write` Bearer credential) creates appointment or capacity services with bilingual name/description, duration (5–1440 minutes), optional price (`>= 0`, max 2 decimals), 3-char uppercase ISO 4217 currency, and active/public flags. Creating an active service enforces the workspace's `service_catalog` module entitlement and unit limit transactionally.

**Acceptance Scenarios**:
1. **Given** an owner with `service_catalog` enabled and available capacity, **When** `POST /v1/services` is called, **Then** `201 Created` is returned with `ETag: "v1"` and `service.created` is recorded.
2. **Given** `service_catalog` is disabled or at unit limit, **When** `POST /v1/services` (or reactivating `is_active: false -> true`) is called, **Then** `403 entitlement_required` or `403 plan_limit_reached` is returned.
3. **Given** concurrent `POST /v1/services` calls when 1 slot remains, **Then** only 1 succeeds and the other receives `403 plan_limit_reached`.

---

### User Story 2 - Read and Update Service with Optimistic Concurrency (Priority: P1)

Reading `GET /v1/services/{id}` returns `200 OK` with `ETag: "v<version>"`. Updating `PATCH /v1/services/{id}` requires `If-Match: "v<version>"` (`428`/`412` on missing/stale), supports optional `Idempotency-Key`, enforces `service_catalog` capacity when reactivating `is_active: False -> True`, and emits `service.updated` only on real changes.

---

### User Story 3 - Tenant Isolation & Dual-Channel Access (Priority: P2)

Cross-tenant or non-owner lookups return `404 not_found`. Bearer credentials require `catalog:read` for `GET` and `catalog:write` for `POST`/`PATCH`.

## Requirements

- **FR-001**: `Service` belongs to `Workspace`, with `name` (required bilingual `{ar?, en?}`), `description` (optional bilingual `{ar?, en?}`, default `{}`), `booking_model` (`"appointment"` | `"capacity"`, default `"appointment"`), `duration_minutes` (5..1440), `price_amount` (`Decimal(12,2) >= 0` or `null`), `currency` (3-char uppercase ISO 4217), `is_active` (bool, default `True`), `is_public` (bool, default `True`), `version` (starts at `1`).
- **FR-002**: Dual-channel auth (`Session + CSRF + Modora-Workspace` or `Bearer` `catalog:read`/`catalog:write`) and fail-closed Redis rate limiting.
- **FR-003**: `service.created` and `service.updated` events emitted inside the same transaction with minimal payload `{object: "service", id, booking_model, duration_minutes, price_amount, currency, is_active, is_public, updated_at}`.
- **FR-004**: Invariant I12 — zero clinical or medical fields.
- **FR-005**: Invariant I3 — strict workspace scoping; cross-tenant/missing IDs return `404 not_found`.
