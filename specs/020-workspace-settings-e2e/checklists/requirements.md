# Specification Quality Checklist — Integrate Workspace Settings End to End

**Created** 2026-12-23 · [Specification](../spec.md)

- [x] Uses exact existing scope strings (`workspace_settings:read`, `workspace_settings:write`) from P2.01.
- [x] Preserves existing P1.05 `ETag`/`If-Match` concurrency guard (`428`/`412`) and optional P2.03 `Idempotency-Key` support.
- [x] Mutually exclusive Bearer vs Session auth with `Vary: Cookie, Authorization, Modora-Workspace, Accept-Language`.
- [x] `record_workspace_updated` attributes `actor.type` as `"member"` or `"api_credential"`.
- [x] All 6 P2 Exit Check criteria map cleanly to automated backend and Playwright E2E tasks.
- [x] Zero new migrations and zero new runtime dependencies.
