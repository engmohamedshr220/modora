# Implementation Tasks — Versioned OpenAPI, Error & Pagination Contracts

**Feature** P2.02 · **Branch** `014-openapi-contracts`

[Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [OpenAPI contract](contracts/openapi-contract.md) · [Quickstart](quickstart.md)

Follow the phases in order. Tasks marked `[P]` in the same phase can run independently in different files after their prerequisites.

## Phase 1 — Shared Contract Helpers (`modora/api/`)

- [X] T001 Create `modora/api/__init__.py` and `modora/api/transport.py` implementing `resolve_request_id(request)`, `locale_for(request)`, `problem_response(request, code, status, english, arabic, *, errors=(), retry=None, allow=None, headers=None)`, and `V1ContractMiddleware`. **Prerequisite** none. **Done when** `V1ContractMiddleware` sets `request.modora_request_id` (echoing only canonical lowercase UUIDs, otherwise generating UUIDv4) and sets response header `Modora-Request-Id` on every `/v1/*` path; `problem_response` returns `application/problem+json` with all 7 fields (`type: "/errors/<code>"`, `title`, `status`, `code`, `detail`, `request_id`, `errors[]`) localized for `ar`/`en` via `Accept-Language`.
- [X] T002 [P] Create `modora/api/pagination.py` implementing `parse_pagination(request, *, default=25, maximum=100)`, `build_page_link(request, base_path, limit, cursor)`, `page_envelope(results, next_url, previous_url)`, and `SignedCursorCodec(salt)`. **Prerequisite** none. **Done when** default `limit` is `25`, max is `100`, invalid/duplicate `limit` or unknown query params raise `ValueError` with field name (`limit` / `query`), `cursor` max length is `1024`, and `SignedCursorCodec` enforces workspace scope, direction (`next`/`previous`), timezone-aware timestamp, and canonical UUID.
- [X] T003 Register `modora.api.transport.V1ContractMiddleware` immediately before `apps.identity.api.session_transport.SessionResponseMiddleware` in `modora/settings.py`. **Prerequisite** T001. **Done when** `MIDDLEWARE` order places `V1ContractMiddleware` before `SessionResponseMiddleware` and `SessionMiddleware`.

**Blocking checkpoint.** Complete T001–T003 and verify `uv run ruff check modora/api modora/settings.py`.

## Phase 2 — Unify Existing `/v1/` API Transports (User Stories 2 & 3)

**Independent test.** Every existing `/v1/` module (`identity`, `workspaces`, `api_credentials`) echoes valid `Modora-Request-Id`, returns unified `application/problem+json` (`type: "/errors/<code>"`, always-present `errors[]`, localized AR/EN), and `api_credentials` keeps identical cursor pagination behavior.

- [X] T004 [P] [US2] Update `apps/identity/api/transport.py`, `apps/identity/api/session_transport.py`, and `apps/identity/api/views.py` to delegate `locale_for`, `request_id`, and Problem Details rendering to `modora.api.transport`. Remove `uuid.uuid4()` generation inside `registration()` so `/v1/identity/registrations/*` echoes valid `Modora-Request-Id` and sets `Vary: Accept-Language`. **Prerequisite** T003. **Done when** all `identity` errors use `type: "/errors/<code>"`, include `errors[]` with `{field, code, message}` when field-level errors exist, and preserve all existing status codes, `Retry-After`, `Allow`, `Cookie`, and `Origin`/CSRF behavior.
- [X] T005 [P] [US2] Update `apps/workspaces/api/transport.py` to delegate `workspace_problem()` to `modora.api.transport.problem_response()`. **Prerequisite** T003. **Done when** all workspace error codes, localized messages, `errors[]`, `Retry-After`, and `Allow` headers match existing behavior with zero code duplication.
- [X] T006 [P] [US2] [US3] Update `apps/integrations/api/transport.py`, `apps/integrations/api/credentials.py`, and `apps/integrations/infrastructure/credentials.py` to delegate Problem Details rendering to `modora.api.transport.problem_response()`, pagination parsing/linking/envelope to `modora.api.pagination`, and cursor signing/decoding to `SignedCursorCodec(salt="modora.api_credentials.cursor.v1")`. **Prerequisite** T002, T003. **Done when** `api_credentials` errors use `type: "/errors/<code>"` and always include `errors[]`, `WWW-Authenticate: Bearer` is preserved on `401` from `/v1/api_credentials/self`, and existing P2.01 cursors remain valid.

**Blocking checkpoint.** Complete T004–T006 and run `uv run ruff check .`. Update any existing test assertions in `apps/identity/tests/`, `apps/workspaces/tests/`, or `apps/integrations/tests/` that asserted legacy `/problems/` or omitted `errors[]`.

## Phase 3 — OpenAPI 3.1 Document & Endpoint (User Story 1)

**Independent test.** `GET /v1/openapi.json` returns `200 OK`, `application/json`, OpenAPI `3.1.0`, zero DB/Redis calls, and covers all 20 registered `/v1/` paths (22 operations).

- [X] T007 [US1] Create `modora/api/openapi.py` implementing `build_openapi_document()` returning a deterministic OpenAPI `3.1.0` dict matching [data-model.md](data-model.md) and [contracts/openapi-contract.md](contracts/openapi-contract.md). Include all 20 `/v1/` paths (22 operations) across `identity`, `workspaces`, `api_credentials`, and `meta`, plus `securitySchemes`, `parameters`, `headers`, `schemas` (`ProblemDetail`, `FieldError`, `CursorPage`, resource schemas, request body schemas), and `responses`. **Prerequisite** T001, T002. **Done when** `build_openapi_document()` returns valid pure-Python JSON-serializable data with `openapi == "3.1.0"`, relative server URL `"/"`, and zero secrets or internal hostnames.
- [X] T008 [US1] Create `modora/api/views.py` implementing `openapi_document(request)` and register `path("v1/openapi.json", openapi_document)` in `modora/urls.py`. **Prerequisite** T007. **Done when** `GET /v1/openapi.json` returns `200` `application/json` with `Cache-Control: no-cache` and `Vary: Accept-Language`; non-GET returns `405 method_not_allowed` (`Allow: GET`); unexpected query params or non-empty body return `400 validation_error`.

**Blocking checkpoint.** Complete T007–T008 and run `uv run ruff check modora/api modora/urls.py`.

## Phase 4 — Contract Tests, Drift Gate & Verification

- [X] T009 [US1] [US2] [US3] Create `tests/test_openapi_contract.py` verifying:
  1. `GET /v1/openapi.json` returns `200`, `application/json`, `openapi == "3.1.0"`, `Modora-Request-Id`, zero DB queries, and rejects non-GET (`405`), query params (`400`), and request body (`400`).
  2. Live Django URL-resolver drift check: recursively enumerates every registered pattern under `/v1/`, normalizes `<str:identifier>` → `{id}`, and asserts exact 1:1 path and HTTP method equality with `document["paths"]`.
  3. Structural OpenAPI 3.1 validation: every `$ref` resolves inside the document; `ProblemDetail`, `FieldError`, `CursorPage`, and all 3 `securitySchemes` exist; no secret/internal-host leaks.
  4. `Modora-Request-Id` echo (valid lowercase UUID) and regeneration (missing, uppercase, whitespace, CRLF) across `/v1/identity/registrations/*`, `/v1/identity/sessions/csrf`, `/v1/workspaces/owned`, `/v1/api_credentials/self`, and `/v1/openapi.json`.
  5. Problem Details envelope (`type: "/errors/<code>"`, all 7 keys, localized `ar` vs `en` via `Accept-Language`) across `identity`, `workspaces`, `api_credentials`, and `openapi`.
  6. Pagination helper contract (`limit` default 25, min 1, max 100, invalid/duplicate `limit`, unknown query param, tampered/cross-workspace cursor, `{next, previous, results}` envelope).
  **Prerequisite** T004–T008. **Done when** `python -m pytest tests/test_openapi_contract.py` passes completely.
- [X] T010 Register `tests/test_openapi_contract.py` in `scripts/verify-backend.sh`. **Prerequisite** T009. **Done when** `bash scripts/verify-backend.sh` runs `tests/test_openapi_contract.py` alongside existing suites and exits `0` with no ruff issues, no migration drift, and all tests passing.

## Dependencies and Implementation Strategy

- T001 and T002 can run in parallel. T003 depends on T001.
- T004, T005, and T006 can run in parallel after Phase 1.
- T007 and T008 run sequentially in Phase 3 (independent of T004–T006 except for shared helpers).
- T009 verifies all three user stories together; T010 locks the drift test into the backend verification gate.
