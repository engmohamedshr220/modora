# Implementation Tasks — Webhook Endpoint Subscriptions & Signing Secrets

**Feature** P2.04 · **Branch** `016-webhook-subscriptions`

[Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [HTTP contract](contracts/http.md) · [Quickstart](quickstart.md)

## Phase 1 — Foundation (Domain, Permissions, Schema, Infrastructure)

- [X] T001 [P] Create `apps/integrations/domain/webhooks.py` (pure Python: NFC label validation, `ALLOWED_EVENT_TYPES = ("workspace.created", "workspace.updated")`, `validate_event_types()`, URL syntax validation, `secret_prefix()`, `STATUSES = ("active", "disabled")`). **Prerequisite** none.
- [X] T002 [P] Extend `apps/workspaces/domain/permissions.py` and `apps/workspaces/application/permissions.py` with `MANAGE_WEBHOOKS = "webhooks:manage"` and `owner_membership_for(account_id, workspace_id, permission, lock=False)` preserving `Workspace` → `Membership` lock order. **Prerequisite** none.
- [X] T003 Add `WebhookEndpoint` and `WebhookSigningSecret` to `apps/integrations/models.py` and create `apps/integrations/migrations/0004_webhook_endpoints.py` matching [data-model.md](data-model.md). **Prerequisite** T001.
- [X] T004 [P] Create `apps/integrations/infrastructure/webhooks.py` with `WebhookSecretTokens`, `WebhookSecretCipher` (Fernet, fail-closed if key missing), and `DestinationUrlValidator` (DNS resolution + IP blocklist for private/loopback/link-local/metadata/multicast/unspecified/reserved). **Prerequisite** T001.
- [X] T005 [P] Create `apps/integrations/application/webhook_types.py` with immutable metadata, one-time result (hiding plaintext in `__repr__`), and typed errors. **Prerequisite** T001, T003.
- [X] T006 Add `WEBHOOK_SIGNING_SECRET_KEY`, `WEBHOOK_ALLOW_LOOPBACK_HTTP`, `WEBHOOK_SECRET_ROTATION_GRACE_HOURS = 24`, and `WEBHOOK_LIMITS` to `modora/settings.py`. **Prerequisite** none.

**Blocking checkpoint.** Complete T001–T006 and run `uv run ruff check apps/integrations apps/workspaces modora/settings.py`.

## Phase 2 — Application, HTTP API & OpenAPI (User Stories 1–3)

- [X] T007 [US1] [US2] [US3] Implement `WebhookManagement` in `apps/integrations/application/webhooks.py` (`list_endpoints`, `get_endpoint`, `create_endpoint`, `update_endpoint`, `rotate_secret`, `disable_endpoint`, `enable_endpoint`) and bind in `apps/integrations/bootstrap.py`. Ensure SSRF DNS check runs **outside** `transaction.atomic()`. **Prerequisite** T002–T006.
- [X] T008 [US1] [US2] [US3] Implement HTTP handlers in `apps/integrations/api/webhooks.py`, register routes in `apps/integrations/api/urls.py`, extend `apps/identity/api/session_transport.py` (`is_webhook_path` for `Origin`/CSRF/`Vary`/`no-store`), and update `modora/api/openapi.py` with the 5 new paths (7 operations). **Prerequisite** T007.

**Blocking checkpoint.** Run `uv run ruff check . && uv run pytest tests/test_openapi_contract.py`.

## Phase 3 — Backend Tests

- [X] T009 [P] Add `apps/integrations/tests/test_webhook_policy.py` (label, event types, URL syntax, SSRF IP/DNS blocklist including `169.254.169.254` and IPv6 loopback/private). **Prerequisite** T004.
- [X] T010 [P] Add `apps/integrations/tests/test_webhook_management.py` (CRUD, pagination, idempotent create/rotate replay with no secret redisclosure, `PATCH` forbids `status`, disable/enable idempotency, two-workspace `404` isolation, RBAC, Fernet encryption, missing key `503`, Redis outage `503`). **Prerequisite** T008.
- [X] T011 [P] Add `apps/integrations/tests/test_webhook_concurrency.py` (`TransactionTestCase` for concurrent rotations leaving exactly one primary secret and valid 24h overlap on the previous secret). **Prerequisite** T008.

## Phase 4 — Bilingual Frontend UI & E2E (User Story 4)

- [X] T012 [US4] Create `frontend/src/workspaces/webhookApi.ts` and `frontend/src/workspaces/WorkspaceWebhooks.tsx`, mount in `frontend/src/workspaces/WorkspacePage.tsx`, and add EN/AR copy in `frontend/src/i18n/messages.ts` reusing `WorkspaceCredentials.tsx` patterns (`<bdi>`, `dir="ltr"`, `crypto.randomUUID()`, inline confirmations, `flushSync` secret wipe on hide/visibilitychange/reload). **Prerequisite** T008.
- [X] T013 [US4] Add `frontend/tests/workspace-webhooks.spec.ts` covering EN & AR create, reveal-once secret wipe on reload/visibilitychange, edit, rotate secret, disable/enable, and SSRF validation errors. **Prerequisite** T012.
- [X] T014 Run `bash scripts/verify-backend.sh` and `cd frontend && npm run typecheck && npm run build && npm run test:e2e`. **Prerequisite** T009–T013.
