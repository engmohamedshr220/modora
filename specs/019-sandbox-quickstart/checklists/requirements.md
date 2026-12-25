# Specification Quality Checklist — Isolated Sandbox, Test Data & Developer Quickstart

**Created** 2026-12-23 · [Specification](../spec.md)

- [x] `seed_sandbox` requires explicit `MODORA_SANDBOX_ENABLED=1` opt-in guard (never relies on `DEBUG=False`).
- [x] Uses RFC 2606 `.invalid` email domain and prints API credential secret once without logging.
- [x] `docs/developer-quickstart.md` matches live `/v1/openapi.json` contracts and includes constant-time HMAC-SHA256 verification.
- [x] `scripts/verify-sandbox-quickstart.py` exercises real local stack and cleans up disposable data.
- [x] Zero new migrations and zero new runtime dependencies.
