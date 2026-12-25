# Implementation Plan — Integrate Workspace Settings End to End

**Feature** P2.08 · **Branch** `020-workspace-settings-e2e` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Connect external Bearer API credentials (`workspace_settings:read` / `workspace_settings:write`) to `/v1/workspaces/current` alongside the existing dashboard session path, sharing `apps/workspaces/application/settings.py`. Preserve `ETag`/`If-Match` optimistic concurrency (`428`/`412`), add optional `Idempotency-Key` support via P2.03 `IdempotencyService.run_atomic`, attribute `workspace.updated` events with `actor.type` (`member` vs `api_credential`), update `/v1/openapi.json`, and run the 6-point P2 Exit Check end to end.

## Project Structure

| Path | Responsibility |
| --- | --- |
| `apps/integrations/application/events.py` | Extend `record_workspace_updated()` with optional `actor_type="member", actor_id=None` (backwards compatible). |
| `apps/workspaces/application/settings.py` | Add actor-neutral `read_for_credential(workspace_id)` and `update_for_credential(credential_id, workspace_id, values, expected_etag, source, request_id, idempotency_key=None)` sharing the same validation, locking, `ETag`/`If-Match`, and event recording logic. |
| `apps/workspaces/api/settings_views.py` | Dispatch Bearer auth (`Authorization` header, no cookie, no `Modora-Workspace`, scope checks) vs existing session auth; handle optional `Idempotency-Key` and `Idempotent-Replayed: true`. |
| `apps/identity/api/session_transport.py` | Include `Authorization` in `Vary` on `/v1/workspaces/current`. |
| `modora/api/openapi.py` | Document dual security schemes (`platformSession` OR `workspaceCredential`) and optional `Idempotency-Key` on `/v1/workspaces/current`. |
| `apps/workspaces/tests/test_workspace_settings_e2e.py` | Full backend P2 Exit Check suite (Bearer read/write, scope denials, revoked key `401`, `ETag`/`If-Match`, optional `Idempotency-Key`, signed webhook delivery, rollback leaves 0 events/deliveries, retry same `Modora-Event-Id`, manual replay). |
| `frontend/tests/workspace-settings-cross-channel.spec.ts` | Playwright E2E verifying API change visible in dashboard UI and dashboard UI change reconciled via API + signed webhook delivery. |

## Execution Order

1. Extend `record_workspace_updated()` with actor attribution.
2. Add credential-facing methods on `SettingsService` reusing existing validation, locking, `ETag`, and optional `IdempotencyService`.
3. Update `settings_views.py`, `Vary` headers, and `modora/api/openapi.py`.
4. Add `test_workspace_settings_e2e.py` and `workspace-settings-cross-channel.spec.ts`.
5. Run full P2 Exit Check (`bash scripts/verify-backend.sh`, frontend build + E2E, `gitleaks`).

## Planning Artifacts

[Research](research.md) · [Data model](data-model.md) · [HTTP contract](contracts/http.md) · [Quickstart](quickstart.md) · [Tasks](tasks.md)
