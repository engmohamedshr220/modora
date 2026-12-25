# Research — Webhook Endpoint Subscriptions & Signing Secrets

**Feature** P2.04 · **Branch** `016-webhook-subscriptions` · **Date** 2026-12-23 · [Specification](spec.md)

## Existing Codebase Patterns Reused

1. **Pure-Python validation (`apps/integrations/domain/credentials.py`):**
   - NFC label normalization (1–80 chars, rejecting `Cc`/`Cf`/`Cs` Unicode categories and secret prefixes). Reuse pattern in `apps/integrations/domain/webhooks.py` (also rejecting `whsec_` in labels).
2. **Encrypted storage (`apps/identity/infrastructure/credentials.py`):**
   - Uses `cryptography.fernet.Fernet(key.encode())` (already installed in `pyproject.toml`). Missing key disables crypto cleanly (`self.cipher = None`) and fails closed (`503 service_unavailable`) on create/rotate.
3. **Owner-only RBAC & lock ordering (`apps/workspaces/application/permissions.py`):**
   - `credential_owner_membership(account_id, workspace_id, lock=True)` acquires `Workspace` row lock first, then `Membership` row lock. Extend `apps/workspaces/domain/permissions.py` and `permissions.py` with `MANAGE_WEBHOOKS = "webhooks:manage"` (granted to `owner`) via a shared `owner_membership_for(account_id, workspace_id, permission, lock=False)` helper.
4. **Shared contracts from P2.02 & P2.03:**
   - `modora/api/transport.py` (`V1ContractMiddleware`, `problem_response` with `type: "/errors/<code>"` and `errors[]`).
   - `modora/api/pagination.py` (`parse_pagination`, `build_page_link`, `page_envelope`, `SignedCursorCodec(salt="modora.webhook_endpoints.cursor.v1")`).
   - `modora/redis_admission.py` (`SharedRateLimiter` reusing Lua `ADMIT`).
   - `modora/api/openapi.py` (update with the 5 new `/v1/webhook_endpoints*` paths to satisfy the route-coverage drift test).
5. **Frontend patterns (`frontend/src/workspaces/WorkspaceCredentials.tsx`):**
   - `role="status"` / `role="alert"`, `<bdi>` for user-entered labels, `dir="ltr"` for URLs/secrets/timestamps, `crypto.randomUUID()` idempotency keys, inline confirmations, `flushSync` secret wipe on `visibilitychange` / `pagehide` / unmount.

## Key Design Decisions

### Decision 1 — Separate metadata-only idempotency for create & rotate
Like P2.01, webhook create and secret rotation disclose a plaintext secret **once**. Storing the secret in `IdempotencyRecord.response_body` would violate `docs/contract-conventions.md` Part B §7 ("shown once, stored encrypted and never logged"). Therefore:
- Store `key_digest` and `fingerprint` on a small dedicated `WebhookActionReceipt` OR directly on `WebhookSigningSecret` (`create`/`rotate` columns: `action`, `key_digest`, `fingerprint`, unique per `(endpoint_workspace, actor_account_id, action, key_digest)`).
- Putting `key_digest`, `fingerprint`, `actor_account_id`, `action` directly on `WebhookSigningSecret` (Wait: even cleaner — `endpoint` belongs to `workspace`, so adding `workspace_id`, `actor_account_id`, `action` (`"created"`/`"rotated"`), `key_digest`, `fingerprint` on `WebhookSigningSecret` avoids a third table!) gives metadata-only replay with zero extra joins and zero plaintext stored anywhere.

### Decision 2 — Perform DNS SSRF resolution outside DB transactions
DNS lookup (`socket.getaddrinfo`) can block for milliseconds to seconds. Always run `validate_destination_url()` (syntax + DNS resolution + `ipaddress` private/loopback/link-local/metadata/multicast/reserved checks) **before** calling `transaction.atomic()`, respecting Modora's "never hold DB locks during external I/O" invariant.

### Decision 3 — Explicit action endpoints for state changes
Per `docs/contract-conventions.md` Part A §3, `status` is never writable via `PATCH`. Use explicit `POST /v1/webhook_endpoints/{id}/disable` and `POST /v1/webhook_endpoints/{id}/enable` actions. Both are idempotent no-ops when already in the target state.

### Decision 4 — Initial allow-listed event types
Start with the core workspace events already emitted in P1+:
- `workspace.created`
- `workspace.updated`
(Future modules like P5 booking or P10 payments append their event types alongside their entitlement checks.)
