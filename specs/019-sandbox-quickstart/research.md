# Research — Isolated Sandbox, Test Data & Developer Quickstart

**Feature** P2.07 · **Branch** `019-sandbox-quickstart` · **Date** 2026-12-23 · [Specification](spec.md)

## Design Decisions

1. **Explicit opt-in guard (`MODORA_SANDBOX_ENABLED=1`):** Never infer "development" from `DEBUG=False` (Modora always runs `DEBUG=False` even locally!). Require explicit `os.environ.get("MODORA_SANDBOX_ENABLED") == "1"` so `seed_sandbox` can never accidentally run in production.
2. **RFC 2606 `.invalid` domain:** Sandbox accounts use `sandbox-<short_id>@example.invalid` so they can never collide with real user emails or trigger real external email delivery.
3. **Zero new migrations & zero new dependencies:** `seed_sandbox` reuses existing `PlatformAccount`, `Workspace`, `Membership`, `ApiCredential`, `CredentialLifecycleEntry`, and optional `record_workspace_updated` event via a short `transaction.atomic()` block.
4. **Loopback webhook receiver inside `scripts/verify-sandbox-quickstart.py`:** Uses Python stdlib `http.server.ThreadingHTTPServer` bound to `127.0.0.1:0` (ephemeral port) strictly under local verification mode (`WEBHOOK_ALLOW_LOOPBACK_HTTP=1`) to verify the real HMAC-SHA256 `Modora-Signature` header end-to-end and verify timestamp tolerance.
5. **No fake/committed secrets:** `docs/developer-quickstart.md` uses `<API_CREDENTIAL>` / `<WEBHOOK_SIGNING_SECRET>` placeholders exclusively so `gitleaks` stays green.
