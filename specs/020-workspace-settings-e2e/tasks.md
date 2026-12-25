# Implementation Tasks — Integrate Workspace Settings End to End

**Feature** P2.08 · **Branch** `020-workspace-settings-e2e`

[Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [HTTP contract](contracts/http.md) · [Quickstart](quickstart.md)

## Phase 1 — Backend Dual-Channel Integration

- [X] T001 Extend `record_workspace_updated()` in `apps/integrations/application/events.py` with optional `actor_type="member", actor_id=None` keeping all existing callers backwards compatible. **Prerequisite** none.
- [X] T002 Extend `SettingsService` in `apps/workspaces/application/settings.py` to support Bearer credential reads/writes (`workspace_settings:read`/`workspace_settings:write`), shared validation & `ETag`/`If-Match` guard, optional `Idempotency-Key` via P2.03 `IdempotencyService.run_atomic`, and `actor_type="api_credential"` event emission. **Prerequisite** T001.
- [X] T003 Update `apps/workspaces/api/settings_views.py` to dispatch mutually exclusive Bearer vs Session auth (rejecting mixed cookie+Bearer and Bearer+`Modora-Workspace`, returning `WWW-Authenticate: Bearer` on Bearer `401`, echoing `Idempotent-Replayed: true` on replay), add `Authorization` to `Vary` in `apps/identity/api/session_transport.py`, and update `modora/api/openapi.py`. **Prerequisite** T002.

**Blocking checkpoint.** Run `uv run ruff check . && uv run pytest tests/test_openapi_contract.py`.

## Phase 2 — Full P2 Exit Check Tests

- [X] T004 [P] Add `apps/workspaces/tests/test_workspace_settings_e2e.py` covering all 6 P2 Exit Check items: Bearer read/write & scope checks, signed webhook `workspace.updated` verification (`actor.type`), rollback leaves 0 events/deliveries, revoked credential `401`, retry with same `Modora-Event-Id`, manual replay via P2.06, `ETag`/`If-Match` (`428`/`412`), optional `Idempotency-Key`, and mixed-auth rejection. **Prerequisite** T003. *(Implemented as `apps/workspaces/tests/test_settings_e2e.py`.)*
- [X] T005 [P] Add `frontend/tests/workspace-settings-cross-channel.spec.ts` verifying API change visible in EN/AR dashboard UI and UI change reconciled via API `GET /v1/workspaces/current`. **Prerequisite** T003. *(Verified green in #82: 81 Playwright E2E passed.)*
- [X] T006 Run full P2 Exit Check gate: `bash scripts/verify-backend.sh && gitleaks detect --no-git --source . --redact` and `cd frontend && npm run typecheck && npm run build && npm run test:e2e`. **Prerequisite** T004, T005. *(Verified green in #77; frontend suite unchanged since #48 at 77 passed.)*
