# Implementation Plan: Plan Access and Usage Limits

**Feature ID**: `042-plan-access-limits` (P5.02)

## Architecture & Layer Boundaries

Follows `docs/architecture.md` Layer Responsibilities:

1. **Domain** (`apps/workspaces/domain/plan_access.py`)
   - Pure Python module, zero Django/DRF imports.
   - Constants: `PLAN_TIER_STANDARD = "standard"`, `COMMERCIAL_STATUS_PENDING = "pending_p10"`, `NEAR_LIMIT_RATIO = 0.8`.
   - `evaluate_usage_status(module_code, is_enabled, unit_limit, current_usage)` returning `disabled`, `unlimited`, `ok`, `near_limit`, `at_limit`, or `over_limit`.
   - `build_module_access_item(...)` computing `remaining_units`, `limit_reached`, `upgrade_needed`.
   - `build_plan_access_snapshot(workspace_id, items, *, plan_tier, version)` returning deterministic JSON shape with sorted module order.

2. **Application** (`apps/workspaces/application/plan_access.py`)
   - `PlanAccessService` accepting `session_resolver` and optional `count_services` callback (injected from caller/wiring to avoid direct cross-app model imports).
   - `read_for_session(token, workspace_id)` — verifies session and workspace membership, reads `WorkspaceEntitlement` rows, computes usage via `count_services`.
   - `read_by_credential(workspace_id)` — reads scoped `WorkspaceEntitlement` rows for Bearer `workspace_settings:read`.
   - `update_module_enabled(token, workspace_id, module_code, is_enabled, expected_etag, request_id)` — owner-only update with stale-ETag check and `record_event` emission. Does not invent commercial billing/pricing/payments.

3. **API** (`apps/workspaces/api/plan_access_views.py`)
   - `GET /v1/workspace_plan_access` supporting session+`Modora-Workspace` or Bearer `workspace_settings:read`.
   - Optional `PATCH /v1/workspace_plan_access` restricted to session owners with CSRF check and `If-Match` precondition for eligible module toggle checks.

4. **Frontend**
   - `frontend/src/workspaces/planAccessApi.ts` — typed API client and TypeScript types.
   - `frontend/src/workspaces/WorkspacePlanAccess.tsx` — bilingual AR/EN RTL/LTR panel with module badges, usage meter, and P10 commercial-pending notice.

## Integration Wiring (Deferred to Coordinator)

- URL route in `apps/workspaces/api/urls.py`
- OpenAPI path entry in `modora/api/openapi.py`
- Component mount in `frontend/src/workspaces/WorkspacePage.tsx`
- Optional shared i18n keys if promoted to `frontend/src/i18n/messages.ts`
