# Implementation Plan — Webhook Endpoint Subscriptions & Signing Secrets

**Feature** P2.04 · **Branch** `016-webhook-subscriptions` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Add workspace-scoped webhook endpoint management and encrypted, reveal-once signing secrets with 24-hour rotation overlap inside `apps/integrations/`. Reuse Modora's existing `Fernet` encryption pattern, owner-only lock ordering, `modora/api/` Problem Details & pagination contracts, `modora/redis_admission.py` shared rate limiter, and `WorkspaceCredentials.tsx` bilingual dashboard patterns.

## Technical Context

- Python 3.12, Django 5.2, PostgreSQL, Redis, `cryptography` (Fernet, already installed), React + TypeScript + Vite. **Zero new dependencies.**
- One additive migration: `apps/integrations/migrations/0004_webhook_endpoints.py`.
- Configuration in `modora/settings.py`: `WEBHOOK_SIGNING_SECRET_KEY`, `WEBHOOK_ALLOW_LOOPBACK_HTTP` (default `False`; never enabled in production), `WEBHOOK_SECRET_ROTATION_GRACE_HOURS = 24`, `WEBHOOK_LIMITS`.
- DNS SSRF validation always executes **before** opening `transaction.atomic()`.

## Project Structure

| Path | Responsibility |
| --- | --- |
| `apps/integrations/domain/webhooks.py` | Pure NFC label validation, event-type allow-list, URL syntax/scheme rules, secret prefix helper, transition rules. |
| `apps/integrations/models.py`, `apps/integrations/migrations/0004_webhook_endpoints.py` | `WebhookEndpoint` and `WebhookSigningSecret` models, partial unique primary secret constraint, retry uniqueness, indexes. |
| `apps/workspaces/domain/permissions.py`, `apps/workspaces/application/permissions.py` | Add `MANAGE_WEBHOOKS = "webhooks:manage"` and generalized `owner_membership_for()` lock helper. |
| `apps/integrations/infrastructure/webhooks.py` | `WebhookSecretCipher` (Fernet), `WebhookSecretTokens` (`whsec_` generator + prefix), `DestinationUrlValidator` (DNS resolution + SSRF IP blocklist). |
| `apps/integrations/application/webhook_types.py` | Typed immutable metadata, one-time result (hiding plaintext in repr), typed errors. |
| `apps/integrations/application/webhooks.py` | `WebhookManagement` (`list_endpoints`, `get_endpoint`, `create_endpoint`, `update_endpoint`, `rotate_secret`, `disable_endpoint`, `enable_endpoint`). |
| `apps/integrations/bootstrap.py` | Wire `webhook_management()` with `SharedRateLimiter`, `SignedCursorCodec("modora.webhook_endpoints.cursor.v1")`, cipher, and SSRF validator. |
| `apps/integrations/api/webhooks.py`, `apps/integrations/api/urls.py`, `apps/identity/api/session_transport.py` | HTTP endpoints, Origin/CSRF/Vary handling for `/v1/webhook_endpoints*`. |
| `modora/api/openapi.py` | Add 5 new paths (7 operations) for `/v1/webhook_endpoints*` to keep drift test passing. |
| `frontend/src/workspaces/webhookApi.ts`, `frontend/src/workspaces/WorkspaceWebhooks.tsx`, `frontend/src/workspaces/WorkspacePage.tsx`, `frontend/src/i18n/messages.ts` | Bilingual AR/EN RTL/LTR management section reusing `WorkspaceCredentials.tsx` patterns. |
| `apps/integrations/tests/test_webhook_*.py`, `frontend/tests/workspace-webhooks.spec.ts` | Policy/SSRF, storage/encryption, API isolation/lifecycle, concurrency, OpenAPI drift, Playwright E2E. |

## Execution Order

1. Domain policy, owner permission, models/migration `0004`, Fernet cipher, SSRF validator, and typed results.
2. Application service (`WebhookManagement`) and bootstrap wiring.
3. HTTP endpoints, `SessionResponseMiddleware` path recognition, and `modora/api/openapi.py` update.
4. Backend tests (policy/SSRF, lifecycle, concurrency, privacy, OpenAPI drift).
5. Bilingual frontend UI (`WorkspaceWebhooks.tsx`) and Playwright E2E (`workspace-webhooks.spec.ts`).

## Planning Artifacts

[Research](research.md) · [Data model](data-model.md) · [HTTP contract](contracts/http.md) · [Quickstart](quickstart.md) · [Tasks](tasks.md)
