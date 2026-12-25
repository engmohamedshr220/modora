# Feature Specification — Webhook Endpoint Subscriptions & Signing Secrets

**Feature** P2.04 · **Branch** `016-webhook-subscriptions` · **Created** 2026-12-23 · **Status** Planned

## User Scenarios & Testing

### User Story 1 — Create and list webhook endpoints with reveal-once signing secret (P1)

As a workspace owner, I want to register an HTTPS webhook destination for specific allow-listed event types and receive a signing secret once so my integration can verify authentic Modora deliveries.

**Independent test.** In the bilingual dashboard, create an active webhook endpoint with a valid HTTPS URL, label, and event types. Copy the revealed signing secret, reload the page, and confirm only metadata and the secret prefix remain visible.

1. **Given** a signed-in active owner, **when** they submit a valid label, HTTPS destination URL, and non-empty allow-listed `event_types`, **then** one `WebhookEndpoint` (`status="active"`) and one encrypted `WebhookSigningSecret` are committed together, and the plaintext secret (`whsec_...`) is returned **once**.
2. **Given** a lost create response and retry with the same `Idempotency-Key`, **when** the request replays, **then** safe metadata is returned with `Idempotent-Replayed: true` and **no** plaintext secret is stored or redisclosed.
3. **Given** a destination URL using `http://`, embedded credentials, a private/loopback/link-local/metadata IP, or disallowed event types, **when** creation is attempted, **then** the server rejects it with `400 validation_error` and creates no endpoint or secret.

### User Story 2 — Update, disable, and enable webhook endpoints (P1)

As a workspace owner, I want to update an endpoint's label, URL, or subscribed event types and explicitly disable or re-enable it so I can manage integrations safely without deleting delivery history.

**Independent test.** Update an endpoint's label and event types via `PATCH`, disable it via `POST /v1/webhook_endpoints/{id}/disable`, verify it rejects a duplicate disable cleanly or remains `disabled`, then re-enable it via `POST /v1/webhook_endpoints/{id}/enable`.

1. **Given** an active endpoint in the owner's workspace, **when** they `PATCH /v1/webhook_endpoints/{id}` with valid `label`, `url`, and/or `event_types`, **then** fields update atomically with SSRF and event-type revalidation. `status` is never writable via `PATCH`.
2. **Given** an active endpoint, **when** the owner calls `POST /v1/webhook_endpoints/{id}/disable`, **then** `status` transitions to `disabled` (idempotent if already disabled).
3. **Given** a disabled endpoint, **when** the owner calls `POST /v1/webhook_endpoints/{id}/enable`, **then** `status` transitions to `active` (idempotent if already active).
4. **Given** an endpoint belonging to another workspace or nonexistent ID, **when** any read/update/action is attempted, **then** the server returns `404 not_found` identically.

### User Story 3 — Rotate signing secrets with bounded dual-secret overlap (P1)

As a workspace owner, I want to rotate an endpoint's signing secret with a bounded grace period so my receiver can deploy the new secret with zero dropped webhook deliveries.

**Independent test.** Rotate an active endpoint's signing secret, confirm a new `WebhookSigningSecret` is returned once while the previous secret remains valid until its `expires_at` grace deadline (default 24 hours).

1. **Given** an active endpoint in the owner's workspace, **when** the owner calls `POST /v1/webhook_endpoints/{id}/rotate_secret` with `Idempotency-Key`, **then** the previous active secret receives `expires_at = now + 24h` (grace window) and exactly one new primary secret is created and returned once.
2. **Given** an exact retry with the same `Idempotency-Key`, **when** the request replays, **then** safe metadata (including secret `prefix` and `expires_at`, never plaintext) is returned with `Idempotent-Replayed: true` and no additional secret is generated.
3. **Given** two concurrent rotations for the same endpoint, **when** both run, **then** DB row locking serializes them cleanly; only valid overlapping secrets exist and no plaintext leaks.

### User Story 4 — Manage webhook endpoints in the bilingual dashboard (P1)

As a workspace owner using Arabic (RTL) or English (LTR), I want to create, list, edit, disable/enable, and rotate webhook endpoint secrets in the dashboard with clear SSRF/validation errors and one-time secret protection.

**Independent test.** In Chromium Playwright tests (EN & AR), create an endpoint, verify secret clears on reload and `visibilitychange`, update URL, rotate secret with inline confirmation, disable and re-enable.

### Edge Cases

- Destination URLs must reject: non-`https` schemes (unless an explicit local-test-only flag permits loopback in dev/test; **production always requires HTTPS**), userinfo (`https://user:pass@host`), fragments (`#...`), ports outside allowed set if desired or standard valid ports, IP literals or DNS resolutions pointing to loopback (`127.0.0.0/8`, `::1`), private (`10/8`, `172.16/12`, `192.168/16`, `fc00::/7`), link-local / cloud metadata (`169.254.0.0/16`, `fe80::/10`, `169.254.169.254`), multicast, unspecified (`0.0.0.0`, `::`), or reserved ranges.
- Event types must be non-empty, unique, allow-listed strings matching the workspace's active entitlements and the owner's permissions.
- Plaintext signing secrets (`whsec_` + 32-byte URL-safe base64) are encrypted at rest via `cryptography.fernet.Fernet` using `WEBHOOK_SIGNING_SECRET_KEY`. Only the short display prefix (e.g., `whsec_abcd...`) and timestamps are ever returned on subsequent reads or replays.
- Secret rotation on a `disabled` endpoint is rejected with `409 invalid_state_transition`.
- Missing `WEBHOOK_SIGNING_SECRET_KEY` fails closed with `503 service_unavailable` on create/rotate rather than storing plaintext.
- Redirects are never followed by Modora's webhook delivery engine (enforced in P2.05 and documented on registration).
- No plaintext secret is ever stored in browser `localStorage`/`sessionStorage`, `IdempotencyRecord`, logs, error responses, or outbound events.

## Requirements

- **FR-001** Persist `WebhookEndpoint` and `WebhookSigningSecret` in `apps/integrations/models.py` (additive migration `0004_webhook_endpoints.py`) with workspace scoping, check constraints, and cursor-pagination index `(workspace, created_at, id)`.
- **FR-002** Validate endpoint labels (NFC 1–80 chars, no control chars or secret patterns), destination URLs (strict HTTPS + SSRF IP/DNS validation rejecting private/loopback/link-local/metadata/multicast/reserved ranges), and allow-listed `event_types` checked against actor permissions and workspace entitlements.
- **FR-003** Encrypt signing secrets at rest with `Fernet` (`WEBHOOK_SIGNING_SECRET_KEY`). Generate secrets server-side with `secrets.token_urlsafe(32)` prefixed `whsec_`. Disclose plaintext **only** in the committed first create or rotate response.
- **FR-004** Expose `/v1/webhook_endpoints` (`GET` cursor-paginated, `POST` idempotent create), `/v1/webhook_endpoints/{id}` (`GET`, `PATCH`), `/v1/webhook_endpoints/{id}/rotate_secret` (`POST` idempotent), `/v1/webhook_endpoints/{id}/disable` (`POST`), and `/v1/webhook_endpoints/{id}/enable` (`POST`), enforcing owner-only RBAC, CSRF/Origin, `Modora-Workspace`, and uniform `404 not_found` across workspaces.
- **FR-005** Support bounded dual-secret rotation overlap (`WEBHOOK_SECRET_ROTATION_GRACE_HOURS = 24`): rotating sets `expires_at = now + 24h` on the previous active secret and creates one new active secret with `expires_at = None`.
- **FR-006** Use shared `modora/api/pagination.py` (salt `modora.webhook_endpoints.cursor.v1`), `modora/api/transport.py` (RFC 9457 AR/EN Problem Details + `Modora-Request-Id`), and `modora/redis_admission.py` (shared Redis rate limits, fail-closed `503`).
- **FR-007** Update `modora/api/openapi.py` in lockstep so the P2.02 route-coverage drift test stays green.
- **FR-008** Add bilingual AR/EN RTL/LTR dashboard UI in `frontend/src/workspaces/WorkspaceWebhooks.tsx` reusing `WorkspaceCredentials.tsx` patterns (cursor paging, `crypto.randomUUID()` idempotency, inline confirmations, reveal-once secret with `flushSync` clearing on hide/visibilitychange/reload).

## Invariants & Allowed Transitions

- **Endpoint status:** `active` ↔ `disabled` only via explicit `POST /disable` and `POST /enable`. `PATCH` never mutates `status`.
- **Secret validity:** A secret is active for signing at instant `t` iff `revoked_at IS NULL AND (expires_at IS NULL OR expires_at > t)`.
- **Secret overlap:** At most one primary (`expires_at IS NULL, revoked_at IS NULL`) secret exists per endpoint (enforced by partial `UniqueConstraint`).
- **SSRF safety:** Destination URL is validated at registration/update time and revalidated again at delivery time (P2.05) to defeat DNS rebinding.
- **Secret confidentiality:** Plaintext secret never leaves memory except in the first committed `201` create or `200` rotate response.

## Permissions & Security

- Owner-only management via `apps/workspaces/application/permissions.py` (new permission `MANAGE_WEBHOOKS = "webhooks:manage"` granted to `owner`), verified with transaction-bound `select_for_update` lock ordering (`Workspace` → `Membership` → `WebhookEndpoint`).
- Cross-workspace and nonexistent endpoint IDs return identical `404 not_found`.
- Shared Redis rate limits enforce `list`, `mutate`, and `toggle` budgets; Redis failure fails closed with `503`.
- Zero database locks held during DNS resolution for SSRF checks (resolve DNS **before** opening `transaction.atomic()`!).

## Failure Cases

| Case | HTTP | `code` |
| --- | --- | --- |
| Invalid label, HTTP/SSRF URL, empty/disallowed `event_types`, invalid `Idempotency-Key` | `400` | `validation_error` |
| Missing/expired session | `401` | `authentication_required` |
| Missing CSRF/Origin, wrong auth channel, non-owner | `403` | `permission_denied` |
| Endpoint not found or in another workspace | `404` | `not_found` |
| Duplicate `Idempotency-Key` with different payload | `409` | `idempotency_key_reused` |
| Rotate secret on disabled endpoint | `409` | `invalid_state_transition` |
| Rate limited | `429` | `rate_limited` (`Retry-After`) |
| Redis down or missing `WEBHOOK_SIGNING_SECRET_KEY` | `503` | `service_unavailable` |

## Success Criteria

- **SC-001** Authorized owner can create, list (cursor-paginated), read, update, disable, enable, and rotate secrets for webhook endpoints in EN and AR UI and via HTTP API. Plaintext secret appears exactly once on create/rotate and never on reload, retry, read, list, error, log, or DB plaintext column.
- **SC-002** SSRF validator rejects `http://`, userinfo, fragments, loopback, private, link-local, metadata (`169.254.169.254`), multicast, and reserved IPs/resolutions. Disallowed or unentitled event types are rejected.
- **SC-003** Secret rotation sets a 24h grace period on the previous secret while keeping at most one primary secret (enforced by PostgreSQL partial unique constraint). Concurrent rotations serialize cleanly on real PostgreSQL.
- **SC-004** OpenAPI drift test, two-workspace isolation tests, `bash scripts/verify-backend.sh`, and Playwright E2E tests (`frontend/tests/workspace-webhooks.spec.ts`) pass with zero new dependencies.

## Dependencies and Assumptions

- Builds on P2.01 (`WorkspaceCredentials` patterns, owner locking), P2.02 (`modora/api/` Problem Details, pagination, OpenAPI drift test), and P2.03 (`SharedRateLimiter`, idempotency conventions).
- Delivery engine, signing headers (`Modora-Signature`), retries, and exhaustion handling are implemented in P2.05.
- Event types initially allow-listed from `docs/contract-conventions.md` Part B §2 (starting with `workspace.created`, `workspace.updated` — extensible per future module entitlements).
