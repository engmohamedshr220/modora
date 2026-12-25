# Feature Specification: Workspace Onboarding (P3.06)

**Feature Branch**: `feat/workspaces`  
**Created**: 2026-12-23  
**Status**: In Progress  
**Input**: P3.06 — Save, resume and confirm onboarding with eligible modules (`GET /v1/onboarding`, `PATCH /v1/onboarding`, `POST /v1/onboarding/confirm`).

## User Scenarios & Testing

### User Story 1 - Save and Resume Onboarding Draft (Priority: P1)

A signed-in workspace owner reads `GET /v1/onboarding` (returning the persisted draft or a side-effect-free virtual default `version: 0` with `ETag: "v0"`), navigates steps (`profile`, `locations`, `services`, `providers`, `customers`, `modules`, `review`), selects eligible modules (`professional_profile`, `service_catalog`), and saves draft state via `PATCH /v1/onboarding` with `If-Match` concurrency control.

### User Story 2 - Atomic & Idempotent Onboarding Confirmation (Priority: P1)

The owner confirms onboarding via `POST /v1/onboarding/confirm` (supporting optional `Idempotency-Key` and optional `{selected_modules?}`). Inside a locked transaction, confirmation grants/enables `WorkspaceEntitlement` records for each selected module (`professional_profile`: `unit_limit=None`, `service_catalog`: `unit_limit=25` if not already set), transitions `status` to `"confirmed"`, sets `confirmed_at`, and emits `onboarding.confirmed`. Subsequent edits or duplicate confirms (with a different `Idempotency-Key`) return `409 invalid_state_transition`.

## Requirements

- **FR-001**: `WorkspaceOnboarding` (`OneToOneField` to `Workspace`) with `status` (`in_progress` | `confirmed`), `current_step`, `selected_modules`, `draft_payload` (max 8KB serialized), `confirmed_at`, `version`.
- **FR-002**: `selected_modules` validated via `is_known_module` from `apps.workspaces.domain.entitlements`; non-empty on confirm.
- **FR-003**: `POST /v1/onboarding/confirm` acquires workspace lock inside `transaction.atomic()`, enforces idempotency, creates/enables `WorkspaceEntitlement` grants, and emits `onboarding.confirmed` (`{object: "workspace_onboarding", id, status: "confirmed", selected_modules, updated_at}`).
- **FR-004**: Invariant I12 — zero clinical or medical fields.
- **FR-005**: Invariant I3 — strict owner membership scoping; cross-tenant lookups return `404 not_found`.
