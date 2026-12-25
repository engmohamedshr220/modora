# Feature Specification: Public Profile Publishing (P3.07)

**Feature Branch**: `feat/workspaces`  
**Created**: 2026-12-23  
**Status**: In Progress  
**Input**: P3.07 — Preview, publish and unpublish a public profile (`/v1/profile/preview`, `/v1/profile/publish`, `/v1/profile/unpublish`, `/v1/public/profiles/{slug}`).

## User Scenarios & Testing

### User Story 1 - Preview Draft or Published Offering (Priority: P1)

A signed-in workspace owner (or `catalog:read` Bearer credential) calls `GET /v1/profile/preview` to inspect the assembled offering (profile, active public locations, active public services, and active providers assigned to them). Draft profiles remain private on `GET /v1/public/profiles/{slug}` (`404 not_found`).

### User Story 2 - Publish and Unpublish with Entitlement & Precondition Gates (Priority: P1)

The owner calls `POST /v1/profile/publish` (with optional `Idempotency-Key`). The backend enforces `professional_profile` module entitlement (`403 entitlement_required`), validates a publishable profile with at least 1 active public location and 1 active public service (`400 validation_error`), transitions `status` to `"published"`, sets `published_at`, increments `version`, and emits `profile.published`. Calling `POST /v1/profile/unpublish` transitions back to `"draft"`, clears `published_at`, and emits `profile.unpublished`.

### User Story 3 - Unauthenticated Public Profile Read (Priority: P1)

Unauthenticated callers fetch `GET /v1/public/profiles/{slug}` (fail-closed Redis IP rate-limited). Published profiles return `200 OK` with the offering shape (excluding private/clinical/customer fields). Draft, unpublished, invalid, or unknown slugs all return identical `404 not_found`.

## Requirements

- **FR-001**: `GET /v1/profile/preview`, `POST /v1/profile/publish`, `POST /v1/profile/unpublish` support dual-channel auth (`Session + CSRF + Modora-Workspace` or `Bearer` `catalog:read`/`catalog:write`).
- **FR-002**: `POST /v1/profile/publish` enforces `require_module_access(workspace_id, PROFESSIONAL_PROFILE)` and requires >= 1 active public `Location` and >= 1 active public `Service`.
- **FR-003**: `GET /v1/public/profiles/{slug}` is unauthenticated, fail-closed IP rate-limited, and returns `404 not_found` for draft/unpublished/invalid/unknown slugs.
- **FR-004**: `profile.published` and `profile.unpublished` events emitted transactionally with minimal payload `{object: "professional_profile", id, slug, status, updated_at}`.
- **FR-005**: Invariant I12 — zero clinical or medical fields; zero private/customer fields in public offering.
