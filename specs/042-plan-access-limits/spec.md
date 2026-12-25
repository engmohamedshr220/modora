# Feature Specification: Plan Access and Usage Limits

**Feature Branch**: `feat/workspaces` (grouped under Phase 5)
**Feature ID**: `042-plan-access-limits` (P5.02)
**Status**: Draft (commercial pricing and trial rules remain open per `docs/roadmap.md`)

## Overview

Workspace owners and permitted members need a clear, server-authoritative view of their workspace's active module entitlements, unit usage versus configured limits, and remaining capacity before hitting plan limits. Commercial billing, pricing tiers, trial durations, and checkout flows remain out of scope (deferred to P10).

## User Stories

### US-1: Read Plan Access and Usage Summary (P1)
As a workspace owner or permitted member (or an integration with `workspace_settings:read`), I can fetch `GET /v1/workspace_plan_access` to see:
- The workspace's current plan tier label (`standard`, `commercial_pending` notice while P10 pricing/trials are open).
- Every known module (`professional_profile`, `service_catalog`, `appointment_booking`) with `is_enabled`, `unit_limit`, `current_usage`, `remaining_units`, `usage_status` (`ok`, `near_limit`, `at_limit`, `over_limit`, `unlimited`, `disabled`), `limit_reached`, and `upgrade_needed`.
- Overall `limit_reached` and `upgrade_needed` flags.

### US-2: Safe Owner-Only Module Toggle Check (P2)
As a workspace owner, I can check or update eligible module entitlement flags via an owner-only application operation guarded by optimistic version/ETag checks and audit event emission, without inventing commercial billing, payment, or pricing logic.

### US-3: Bilingual AR/EN RTL/LTR Plan Access Panel (P1)
As a workspace operator, I can view the `WorkspacePlanAccess` panel in English (LTR) or Arabic (RTL), showing active modules, unit usage bars/meters, near-limit/at-limit indicators, and a clear notice that commercial pricing and trial upgrades are pending P10.

## Functional Requirements

- **FR-001**: `apps/workspaces/domain/plan_access.py` MUST be pure Python (zero Django/DRF imports) defining plan tier labels, usage status evaluation, remaining capacity, limit-reached and upgrade-needed signals, and a deterministic JSON snapshot shape.
- **FR-002**: `apps/workspaces/application/plan_access.py` MUST provide `PlanAccessService` reusing existing `WorkspaceEntitlement` records and obtaining catalog service counts via a callable/application interface (no direct cross-app model imports).
- **FR-003**: Reads MUST enforce workspace scoping for both session+`Modora-Workspace` callers and Bearer `workspace_settings:read` credentials.
- **FR-004**: Any authorized module entitlement update MUST be owner-only, validate module code and `unit_limit` invariants, verify an expected version/stale-edit condition, and emit a domain event inside the transaction.
- **FR-005**: Commercial pricing, trial durations, and payment flows MUST NOT be invented; responses include `commercial_status: "pending_p10"`.

## Open Questions

- Final commercial plan names, pricing, and trial durations remain open in `docs/roadmap.md` until P10.
