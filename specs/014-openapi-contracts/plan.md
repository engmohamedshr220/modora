# Implementation Plan — Versioned OpenAPI, Error & Pagination Contracts

**Feature** P2.02 · **Branch** `014-openapi-contracts` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Publish a deterministic, dependency-free OpenAPI `3.1.0` contract at `GET /v1/openapi.json` covering every registered `/v1/` endpoint, unify `Modora-Request-Id` echo/generation and localized RFC 9457 Problem Details (`application/problem+json` with `type: "/errors/<code>"` and `errors[]`) across all `/v1/` modules, and extract shared cursor pagination helpers without altering existing P1 or P2.01 business behavior or database schemas.

## Technical Context

- Python 3.12, Django 5.2, DRF (existing), PostgreSQL, Redis. **Zero new runtime or dev dependencies.**
- **Zero database migrations.** `GET /v1/openapi.json` is pure in-memory Python data, requires no DB or Redis access, and leaks no secrets or hostnames.
- Pure shared HTTP contract helpers live in `modora/api/` so `apps/identity/`, `apps/workspaces/`, and `apps/integrations/` share one transport contract without cross-domain imports or inventing a synthetic Django app.
- Drift prevention uses Django's live `get_resolver()` in `tests/test_openapi_contract.py` to enforce exact 1:1 path and HTTP method coverage between `modora/urls.py` and `GET /v1/openapi.json`.
- `SessionResponseMiddleware` remains scoped to session/cookie/`Vary`/`Cache-Control: no-store` semantics while a lightweight `V1ContractMiddleware` in `modora/api/transport.py` guarantees `Modora-Request-Id` on **every** `/v1/` request/response (including `/v1/identity/registrations/*` and `/v1/openapi.json`).

## Constitution Check

Apply [AGENTS.md](../../AGENTS.md), [layer responsibilities](../../docs/architecture.md#layer-responsibilities), and [contract conventions](../../docs/contract-conventions.md).

| Gate | Design |
| --- | --- |
| Ownership and layers | `modora/api/` holds transport-only HTTP contract helpers (`request_id`, `locale_for`, `problem_response`, `pagination`, OpenAPI builder). Zero domain rules, ORM models, or provider SDKs live in `modora/api/`. |
| Simplicity & dependencies | Stdlib Python 3.12 + Django 5.2 only. No `drf-spectacular`, `pyyaml`, `jsonschema`, or new Django apps. |
| Tenant scope & privacy | `GET /v1/openapi.json` exposes public schema metadata only (no DB, no tenant IDs, relative server URL `/`). `Modora-Request-Id` strictly enforces canonical lowercase UUID. Errors never leak stack traces, SQL, secrets, or cross-tenant existence. |
| Compatibility | Existing P1/P2.01 success payloads, auth/CSRF/Origin checks, `ETag`/`If-Match`, `Idempotency-Key`, rate limits, and `api_credentials` cursor salt (`modora.api_credentials.cursor.v1`) remain unchanged. Problem Details align on `/errors/<code>` and always-present `errors[]` per `docs/contract-conventions.md` Part A §7. |
| Drift prevention | Automated URL-resolver drift test verifies exact path and HTTP method parity plus `$ref` integrity and required component schemas on every CI run. |

## Project Structure

| Path | Responsibility |
| --- | --- |
| `modora/api/__init__.py` | Package marker. |
| `modora/api/transport.py` | `resolve_request_id()`, `locale_for()`, `problem_response()` (RFC 9457, localized AR/EN, `type: "/errors/<code>"`, always-present `errors[]`), `V1ContractMiddleware` (applies `Modora-Request-Id` to all `/v1/*`). |
| `modora/api/pagination.py` | `parse_pagination(request, default=25, maximum=100)`, `build_page_link()`, `page_envelope()`, `SignedCursorCodec(salt)`. |
| `modora/api/openapi.py` | Deterministic pure-Python OpenAPI `3.1.0` document builder (`build_openapi_document()`) covering all 20 `/v1/` paths (22 operations) and reusable components. |
| `modora/api/views.py` | `openapi_document(request)` view for `GET /v1/openapi.json` (rejects non-GET with `405` + `Allow: GET`, query params/body with `400`, returns `application/json`). |
| `modora/settings.py` | Register `modora.api.transport.V1ContractMiddleware` immediately before `SessionResponseMiddleware`. |
| `modora/urls.py` | Register `path("v1/openapi.json", openapi_document)`. |
| `apps/identity/api/transport.py` | Re-export `locale_for` from `modora.api.transport` for backwards compatibility. |
| `apps/identity/api/session_transport.py` | Delegate `request_id()` and `problem()` to `modora.api.transport.problem_response()`, reusing `request.modora_request_id` set by `V1ContractMiddleware`. |
| `apps/identity/api/views.py` | Use `request.modora_request_id` (instead of generating a fresh UUID) and `modora.api.transport.problem_response()`, adding `Vary: Accept-Language`. |
| `apps/workspaces/api/transport.py` | Delegate `workspace_problem()` to `modora.api.transport.problem_response()` while keeping all workspace error codes/messages unchanged. |
| `apps/integrations/api/transport.py` | Delegate `problem()` to `modora.api.transport.problem_response()` while preserving `WWW-Authenticate: Bearer` on `/v1/api_credentials/self`. |
| `apps/integrations/api/credentials.py` | Reuse `parse_pagination`, `build_page_link`, and `page_envelope` from `modora.api.pagination`. |
| `apps/integrations/infrastructure/credentials.py` | Reuse `SignedCursorCodec(salt="modora.api_credentials.cursor.v1")` from `modora.api.pagination`. |
| `tests/test_openapi_contract.py` | OpenAPI 3.1 structure checks, `$ref` integrity, live Django URL-resolver route/method drift test, DB/Redis-free `GET /v1/openapi.json` test, cross-module `Modora-Request-Id` & Problem Details AR/EN tests, and pagination contract tests. |
| `scripts/verify-backend.sh` | Include `tests/test_openapi_contract.py` in the backend verification gate. |

## Execution Order

1. Add `modora/api/` shared helpers (`transport.py`, `pagination.py`) and register `V1ContractMiddleware` in `modora/settings.py`.
2. Migrate `identity`, `workspaces`, and `integrations` API transport helpers to `modora.api.transport` and `modora.api.pagination` without changing business rules or status codes.
3. Implement `modora/api/openapi.py` and `modora/api/views.py`, wire `v1/openapi.json` in `modora/urls.py`.
4. Add `tests/test_openapi_contract.py` (drift, schema, `$ref`, request ID, Problem Details AR/EN, pagination) and update any existing test assertions that checked legacy `/problems/` or omitted `errors[]`.
5. Register `tests/test_openapi_contract.py` in `scripts/verify-backend.sh` and run full verification.

## Planning Artifacts

[Research](research.md) · [Data model](data-model.md) · [OpenAPI contract](contracts/openapi-contract.md) · [Quickstart](quickstart.md) · [Tasks](tasks.md)
