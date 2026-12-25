# Feature Specification — Integrate Workspace Settings End to End (P2 Exit Check)

**Feature** P2.08 · **Branch** `020-workspace-settings-e2e` · **Created** 2026-12-23 · **Status** Planned

## User Scenarios & Testing

### User Story 1 — Read and update workspace settings via external API credential (P1)

As an external integration developer, I want to read and update `/v1/workspaces/current` using my Bearer API credential (`workspace_settings:read` / `workspace_settings:write`), without a browser session or `Modora-Workspace` header, using the exact same domain rules, `ETag`/`If-Match` concurrency guard, and event emission as the dashboard.

**Independent test.** Issue a credential with `workspace_settings:read` and `workspace_settings:write`, call `GET /v1/workspaces/current` with `Authorization: Bearer <secret>`, capture `ETag`, then `PATCH /v1/workspaces/current` with `If-Match` and `Idempotency-Key`. Confirm `200 OK`, updated `ETag`, and `workspace.updated` event with `actor.type == "api_credential"`.

1. **Given** a valid active credential with `workspace_settings:read`, **when** it calls `GET /v1/workspaces/current` with no `Modora-Workspace` header and no session cookie, **then** the server resolves the workspace implicitly from the credential and returns `200 OK` with `ETag`.
2. **Given** a valid active credential with `workspace_settings:write`, **when** it calls `PATCH /v1/workspaces/current` with matching `If-Match` and valid settings (`default_locale`, `currency`, `time_zone`), **then** the settings update atomically, `record_workspace_updated` emits `workspace.updated` with `actor: {"type": "api_credential", "id": "<credential_id>"}`, and webhooks fan out post-commit via P2.05.
3. **Given** a read-only credential (`workspace_settings:read`), **when** it calls `PATCH /v1/workspaces/current`, **then** the server rejects it with `403 permission_denied` and makes no mutation or event.
4. **Given** a write-only credential (`workspace_settings:write`), **when** it calls `GET /v1/workspaces/current`, **then** the server rejects it with `403 permission_denied`.
5. **Given** mixed auth (`Authorization` + `modora_session` cookie) or explicit `Modora-Workspace` header alongside `Authorization: Bearer`, **when** requested, **then** the server rejects the ambiguity with `403 permission_denied` or `400 validation_error`.
6. **Given** a revoked, expired, or invalid credential, **when** it calls `GET` or `PATCH /v1/workspaces/current`, **then** the server returns `401 authentication_required` with `WWW-Authenticate: Bearer`.

### User Story 2 — Optional idempotent `PATCH` and preserved `ETag`/`If-Match` concurrency (P1)

As an API client, I want `If-Match` optimistic concurrency preserved (`428`/`412`) and optional `Idempotency-Key` support on `PATCH /v1/workspaces/current` so retries after timeouts return the exact original response without emitting duplicate events.

**Independent test.** Send `PATCH /v1/workspaces/current` with `If-Match` and `Idempotency-Key: K1`, then replay the identical request with `K1` and verify `200 OK`, identical body, `Idempotent-Replayed: true`, and only one `workspace.updated` event. Send a stale `If-Match` without replay and verify `412 precondition_failed`.

1. **Given** a `PATCH` request missing `If-Match`, **when** processed, **then** it returns `428 precondition_required`.
2. **Given** a `PATCH` request with a stale `If-Match`, **when** processed (not an idempotent replay), **then** it returns `412 precondition_failed` and leaves settings and events unchanged.
3. **Given** a `PATCH` request with an optional valid `Idempotency-Key`, **when** retried identically, **then** P2.03 `IdempotencyService.run_atomic` returns the original status and body with `Idempotent-Replayed: true` and emits zero duplicate events/deliveries.
4. **Given** a `PATCH` request with a reused `Idempotency-Key` and different payload, **when** processed, **then** it returns `409 idempotency_key_reused`.

### User Story 3 — Cross-channel reconciliation and P2 Exit Check (P1)

As a platform owner, I want to verify the entire P2 platform end to end across both dashboard session and external API credential channels, including signed webhook delivery, rollback safety, credential revocation, and retry/replay recovery.

**Independent test.** Execute the 6-point P2 Exit Check (API read/write → signed webhook receipt → cross-channel UI/API sync → rollback leaves 0 events/deliveries → revoked key `401` → retry same `Modora-Event-Id` & replay exhausted delivery).

1. **Given** an update made via Bearer API credential, **when** the owner opens the dashboard UI, **then** the dashboard displays the updated settings and `workspace.updated` delivery history.
2. **Given** an update made via the dashboard UI, **when** committed, **then** `workspace.updated` (`actor.type == "member"`) is delivered to subscribed endpoints and the external client sees the new values and `ETag` via `GET /v1/workspaces/current`.
3. **Given** an event recording failure forces rollback, **when** the transaction aborts, **then** settings remain unchanged and 0 events / 0 deliveries are persisted or enqueued.
4. **Given** an endpoint fails delivery and later recovers, **when** retried automatically or replayed manually (P2.06), **then** the receiver gets the exact same `Modora-Event-Id` and valid `Modora-Signature`.

## Edge Cases

- Existing P1.05 dashboard session flow (`modora_session` cookie + `Modora-Workspace` + CSRF + `Origin` + `If-Match`) stays 100% backwards-compatible.
- `Vary` header on `/v1/workspaces/current` includes `Cookie, Authorization, Modora-Workspace, Accept-Language` so caches never mix channel responses.
- `PATCH` with unchanged values (no-op diff) emits **no** `workspace.updated` event and keeps `updated_at` unchanged.
- Credential authentication checks source rate limit before DB lookup and credential/workspace rate limits before executing the settings service.
- `workspace_settings:read` / `workspace_settings:write` scopes match the exact existing names in `apps/integrations/domain/credentials.py` and `apps/workspaces/domain/permissions.py` (see `research.md`).
- Optimistic concurrency uses the existing P1.05 `ETag` / `If-Match` contract (`428 precondition_required`, `412 precondition_failed`) rather than a breaking `expected_version` body field.

## Requirements

- **FR-001** Extend `/v1/workspaces/current` (`GET` and `PATCH`) to accept **either** dashboard session auth (`modora_session` + `Modora-Workspace` + CSRF/Origin on `PATCH`) **or** external Bearer API credential auth (`Authorization: Bearer mdc_...`, implicit workspace, `workspace_settings:read` for `GET`, `workspace_settings:write` for `PATCH`). Reject mixed auth and explicit `Modora-Workspace` with Bearer.
- **FR-002** Share one application service (`apps/workspaces/application/settings.py`) for both channels, adding actor-neutral `read_for_actor` / `update_for_actor` (or extending `SettingsService`) so `record_workspace_updated` emits `actor_type="member"` or `"api_credential"` and `actor_id` accordingly.
- **FR-003** Preserve P1.05 `ETag`/`If-Match` optimistic concurrency (`428`/`412`) and no-op update suppression (no event when values are unchanged).
- **FR-004** Support optional `Idempotency-Key` on `PATCH /v1/workspaces/current` via P2.03 `IdempotencyService.run_atomic` returning `Idempotent-Replayed: true` on exact replay and `409 idempotency_key_reused` on fingerprint mismatch.
- **FR-005** Enforce shared Redis rate limits on both channels (`503 service_unavailable` on Redis outage, `429 rate_limited` + `Retry-After` on overflow).
- **FR-006** Update `modora/api/openapi.py` to document Bearer security (`workspaceCredential`) alongside `platformSession` and optional `Idempotency-Key` on `/v1/workspaces/current`, keeping the P2.02 drift test green.
- **FR-007** Verify the full 6-point P2 Exit Check via automated backend tests and Playwright E2E tests.
- **FR-008** Zero new database migrations and zero new runtime dependencies.

## Invariants & Permissions

- **One domain path:** Both channels invoke `SettingsService` inside `apps/workspaces/application/settings.py`. Zero business logic inside API views.
- **Explicit scopes:** `workspace_settings:read` grants `GET` only; `workspace_settings:write` grants `PATCH` only. Write does not imply read.
- **Actor attribution:** `Event.actor_type` is `"member"` for dashboard sessions (`actor_id = membership.id`) and `"api_credential"` for external clients (`actor_id = credential.id`).
- **Channel exclusivity:** A request must use exactly one auth channel (session OR bearer, never both).

## Success Criteria (P2 Exit Check)

- **SC-001** Sandbox client with Bearer credential reads and updates authorized settings via `/v1/workspaces/current` using `ETag`/`If-Match` and optional `Idempotency-Key`; wrong scope returns `403 permission_denied`; revoked/expired credential immediately returns `401 authentication_required` (`WWW-Authenticate: Bearer`).
- **SC-002** Signed webhook receiver verifies `workspace.updated` `Modora-Signature`, timestamp tolerance, stable `Modora-Event-Id`, `actor.type == "api_credential"`, and minimal payload.
- **SC-003** Cross-channel sync: API change is visible in the EN/AR dashboard UI; dashboard UI change emits `workspace.updated` (`actor.type == "member"`) delivered to the webhook receiver and reflected by API `GET`.
- **SC-004** Forced transaction rollback leaves settings unchanged with 0 events and 0 deliveries. Failed delivery retries with identical `Modora-Event-Id` and exhausted delivery replays cleanly via P2.06.
- **SC-005** OpenAPI drift test, `bash scripts/verify-backend.sh`, `cd frontend && npm run test:e2e`, and `gitleaks` all pass with zero new migrations and zero new dependencies.

## Dependencies and Assumptions

- Completes Phase 2 by integrating P2.01 (credentials), P2.02 (OpenAPI/errors/pagination), P2.03 (rate limits/idempotency), P2.04 (webhooks), P2.05 (outbox/delivery), P2.06 (inspection/replay), and P2.07 (sandbox quickstart).
