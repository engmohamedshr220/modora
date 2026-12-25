# Specification Quality Checklist — Shared Rate Limits & Idempotent Writes

**Created** 2026-12-23 · [Specification](../spec.md)

- [x] Shared Redis rate limiter reuses existing Lua `ADMIT` script and preserves all existing namespaces and `salted_hmac` salts.
- [x] `IdempotencyRecord` model in `apps/integrations/models.py` (`0003_*`) covers all constraints, states, indexes, and `>= 24h` retention without storing raw keys or plaintext secrets.
- [x] Replay, `in_progress`, `idempotency_key_reused`, and fail-closed `503` behaviors match `docs/contract-conventions.md` Part A §8 & §10.
- [x] Existing P1.04 (`ProvisioningReceipt`) and P2.01 (`CredentialLifecycleEntry`) flows remain explicitly untouched.
- [x] Bounded hourly Celery Beat cleanup task avoids unbounded deletes or memory growth.
- [x] All `SC-001`..`SC-004` criteria have automated PostgreSQL/Redis verification tasks in `tasks.md`.
