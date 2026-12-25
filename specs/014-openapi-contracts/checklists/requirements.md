# Specification Quality Checklist — Versioned OpenAPI, Error & Pagination Contracts

**Created** 2026-12-23 · [Specification](../spec.md)

- [x] The specification identifies actors, user stories, invariants, permissions, failure cases, and acceptance paths.
- [x] Exact `/v1/` route inventory (20 paths, 22 operations) matches current `modora/urls.py` plus `GET /v1/openapi.json`.
- [x] Existing inconsistencies (`Modora-Request-Id` on registrations, `/problems/` vs `/errors/`, omitted `errors[]`) are documented in `research.md`.
- [x] Problem Details, `Modora-Request-Id`, cursor pagination, and OpenAPI 3.1 contracts align with `docs/contract-conventions.md`.
- [x] Zero new runtime dependencies and zero database migrations are required.
- [x] Each success criterion (`SC-001`..`SC-004`) has an observable, automated verification method.
- [x] `plan.md` keeps DDD layer boundaries clean and `tasks.md` gives sequential, unambiguous tasks with exact file paths and completion checks.
