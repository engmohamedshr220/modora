# Specification Quality Checklist — Webhook Endpoint Subscriptions & Signing Secrets

**Created** 2026-12-23 · [Specification](../spec.md)

- [x] `WebhookEndpoint` and `WebhookSigningSecret` models include Fernet encryption, partial unique primary secret constraint, and 24h rotation overlap.
- [x] SSRF validator blocks non-HTTPS, userinfo, fragments, private/loopback/link-local/metadata/multicast/reserved IPs outside DB transactions.
- [x] API reuses `modora/api/` Problem Details, cursor pagination (`modora.webhook_endpoints.cursor.v1`), `SharedRateLimiter`, and updates `/v1/openapi.json`.
- [x] Bilingual EN/AR RTL/LTR dashboard UI reuses `WorkspaceCredentials.tsx` reveal-once and `flushSync` wipe patterns.
- [x] Zero new Python or JS runtime dependencies required.
