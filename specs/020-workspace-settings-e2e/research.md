# Research — Integrate Workspace Settings End to End

**Feature** P2.08 · **Branch** `020-workspace-settings-e2e` · **Date** 2026-12-23 · [Specification](spec.md)

## Codebase Alignment Notes

1. **Exact scope strings:** `apps/integrations/domain/credentials.py` and `apps/workspaces/domain/permissions.py` use `workspace_settings:read` and `workspace_settings:write` (NOT `workspace:read`/`workspace:write`). P2.08 reuses these exact strings to stay 100% compatible with P2.01 credentials and existing DB constraints.
2. **Exact concurrency mechanism:** `apps/workspaces/application/settings.py` and `apps/workspaces/api/serializers.py` use HTTP `ETag` / `If-Match` (`"workspace-v1:<id>:<updated_at>"`), returning `428 precondition_required` when missing and `412 precondition_failed` when stale. P2.08 preserves this P1.05 contract across both channels rather than introducing a breaking `expected_version` body field.
3. **Event actor attribution:** `apps/integrations/application/events.py` (`record_workspace_updated`) currently hardcodes `actor_type="member"` and `actor_id=membership_id`. Extending it with optional `actor_type="member", actor_id=None` (defaulting to `membership_id` for backwards compatibility) lets P2.08 emit `actor_type="api_credential", actor_id=credential.id` cleanly.
4. **Audit entry attribution:** `WorkspaceAuditEntry.actor_membership_id` is a non-FK `UUIDField` in `apps/workspaces/models.py`. For API credential updates, passing `credential.id` preserves attribution without needing a new migration in P2.08 (and a future audit spec can add an explicit `actor_type` column if ever needed).
5. **Channel routing in `apps/workspaces/api/settings_views.py`:**
   - If `Authorization` header is present:
     - Reject if `modora_session` cookie is also present (`403 permission_denied`).
     - Reject if `Modora-Workspace` header is present (`400 validation_error`, field `"modora_workspace"`).
     - Skip CSRF/Origin check (Bearer auth is immune to browser CSRF).
     - Authenticate via `credential_authentication().authenticate_bearer(token, source)` and check `require_scope(principal, "workspace_settings:read" | "workspace_settings:write")`.
   - Otherwise: run existing dashboard session + `Modora-Workspace` + Origin/CSRF path unchanged.
6. **Cache safety (`Vary`):** Add `Authorization` to `Vary` on `/v1/workspaces/current` in `apps/identity/api/session_transport.py`.
