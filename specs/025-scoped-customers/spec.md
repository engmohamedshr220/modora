# Feature Specification: Scoped Customers & Identity Policy (P3.05)

**Feature Branch**: `feat/workspaces`  
**Created**: 2026-12-23  
**Status**: In Progress  
**Input**: P3.05 — Manage scoped customer contacts and identity rules (`/v1/customer_identity_policy`, `/v1/customers`, `/v1/customers/{id}`).

## User Scenarios & Testing

### User Story 1 - Configure Customer Identity Policy (Priority: P1)

A signed-in workspace owner (or `customers:read`/`customers:write` Bearer credential) reads `GET /v1/customer_identity_policy` (returning the persisted policy or default `version: 0` with `ETag: "v0"`) and updates it via `PATCH /v1/customer_identity_policy`. Switching to `reuse_existing` or adding a match field checks for existing duplicate contacts inside a locked transaction and blocks with `409 conflict` if duplicates exist.

### User Story 2 - Create, Search, and Update Scoped Customers (Priority: P1)

Owners create customers with `full_name`, optional `email` (normalized lowercase), optional `phone` (strict E.164 `^\+[1-9]\d{6,14}$`), `preferred_locale`, `notes`, and `is_active`. Under `reuse_existing`, duplicate `normalized_email` or `normalized_phone` (matching configured `match_fields`) is rejected with `409 conflict` under `lock_workspace()`. `full_name` alone is never used to merge or block.

### User Story 3 - Privacy, Tenant Isolation & Dual-Channel Access (Priority: P1)

`customer.created` and `customer.updated` events strictly exclude PII (`full_name`, `email`, `phone`, `notes`). Cross-tenant lookups return `404 not_found`.

## Requirements

- **FR-001**: `CustomerIdentityPolicy` (`OneToOneField` to `Workspace`) with `mode` (`reuse_existing` | `allow_distinct`), `match_fields` (subset of `["email", "phone"]`, non-empty for `reuse_existing`), `allow_guest_booking`, `version`.
- **FR-002**: `Customer` (`ForeignKey` to `Workspace`) with `full_name`, `email`/`normalized_email`, `phone`/`normalized_phone`, `preferred_locale`, `notes`, `is_active`, `version`, `(workspace, created_at, id)` index.
- **FR-003**: Invariant I7 — strict workspace-scoped uniqueness under `reuse_existing` enforced under `lock_workspace()`.
- **FR-004**: Invariant I12 — zero clinical or medical fields.
- **FR-005**: Strict PII exclusion in `customer.created` / `customer.updated` event payloads (`{object: "customer", id, is_active, updated_at}`).
