# Feature Specification — Versioned OpenAPI, Error & Pagination Contracts

**Feature** P2.02 · **Branch** `014-openapi-contracts` · **Created** 2026-12-23 · **Status** Planned

## User Scenarios & Testing

### User Story 1 — Discover the versioned HTTP contract via OpenAPI 3.1 (P1)

As an external integration developer or frontend engineer, I want to fetch `/v1/openapi.json` and read the exact OpenAPI 3.1 contract for every registered `/v1/` endpoint, its authentication scheme, parameters, request/response schemas, headers, and error responses.

**Independent test.** Request `GET /v1/openapi.json` without credentials, confirm `200 OK` with `application/json`, a valid OpenAPI `3.1.0` document, `Modora-Request-Id` header, and exact route coverage matching every registered `/v1/` URL pattern in `modora/urls.py`.

1. **Given** the running Modora backend, **when** a caller sends `GET /v1/openapi.json`, **then** the server returns `200 OK` with an OpenAPI `3.1.0` JSON document describing every registered `/v1/` endpoint across `identity`, `workspaces`, `api_credentials`, and `openapi` itself.
2. **Given** an endpoint requires authentication, workspace scoping, CSRF, ETag preconditions, or `Idempotency-Key`, **when** an integrator inspects its OpenAPI operation, **then** those headers, security schemes, request bodies, status codes, and error schemas are documented accurately.
3. **Given** a developer adds, renames, or removes a `/v1/` URL pattern without updating the OpenAPI document, **when** the route-coverage drift test runs, **then** the test fails with the exact missing or stale route paths.

### User Story 2 — Receive consistent Request IDs and localized RFC 9457 errors (P1)

As an API client or support engineer, I want every `/v1/` response to carry a `Modora-Request-Id` header and every `/v1/` error response to follow one localized RFC 9457 Problem Details envelope (`application/problem+json`) so clients can handle errors uniformly and correlate failures across Arabic and English locales.

**Independent test.** Send requests with valid UUID, invalid, and omitted `Modora-Request-Id` headers across `identity`, `workspaces`, `api_credentials`, and `openapi` routes, with `Accept-Language: en` and `Accept-Language: ar`. Verify echoed or generated UUIDs and uniform Problem Details JSON with all required fields.

1. **Given** a `/v1/` request with a valid canonical lowercase UUID in `Modora-Request-Id`, **when** any response (success or error) is returned, **then** the response echoes that exact UUID in the `Modora-Request-Id` header and includes the same value in `request_id` for Problem Details bodies.
2. **Given** a `/v1/` request with a missing, malformed, or non-canonical `Modora-Request-Id`, **when** any response is returned, **then** the server generates a fresh UUIDv4, returns it in `Modora-Request-Id`, and uses it in `request_id` on error bodies.
3. **Given** a `/v1/` error occurs, **when** the client sends `Accept-Language: ar` or `Accept-Language: en` (or omits it), **then** the server responds with `Content-Type: application/problem+json` containing `type`, `title`, `status`, `code`, `detail`, `request_id`, and `errors[]` (with `{field, code, message}` entries when field-level details apply), localized in Arabic for `ar*` or English otherwise.
4. **Given** an unauthenticated, forbidden, not-found, conflict, rate-limited, or unexpected error occurs, **when** the Problem Details body is serialized, **then** it reveals no stack traces, SQL, secrets, verifiers, internal paths, or cross-tenant resource existence.

### User Story 3 — Consume bounded cursor-paginated collections (P1)

As an integration developer, I want collection endpoints to share one predictable cursor pagination contract so forward and backward traversal stays stable, bounded, and tenant-isolated.

**Independent test.** Query `GET /v1/api_credentials` with default `limit`, explicit valid `limit` (1–100), invalid `limit` (0, 101, non-numeric, duplicate), valid `cursor`, tampered/wrong-workspace `cursor`, and verify the `{ "next", "previous", "results" }` envelope and `400 validation_error` responses.

1. **Given** a collection endpoint request with no `limit`, **when** the page is returned, **then** the default page size is `25`, the response envelope is `{ "next": <url|null>, "previous": <url|null>, "results": [...] }`, and default ordering is `(created_at, id)`.
2. **Given** a valid `limit` between `1` and `100` inclusive, **when** more items exist before or after the current page, **then** `next` and/or `previous` contain absolute pagination URLs preserving `limit` and an opaque signed `cursor`; otherwise they are `null`.
3. **Given** a missing-bound, out-of-range (`0`, `101`), negative, non-numeric, or duplicate `limit`, unknown query parameter, or malformed/tampered/cross-workspace `cursor`, **when** requested, **then** the server responds with `400 validation_error` Problem Details naming the offending field (`limit`, `cursor`, or `query`).

### Edge Cases

- Non-`/v1/` paths (for example `/healthz`) are outside the OpenAPI `/v1/` contract and do not require Problem Details formatting.
- `GET /v1/openapi.json` rejects unsupported HTTP methods with `405 method_not_allowed` (`Allow: GET`) and rejects unexpected query parameters with `400 validation_error` (`field: "query"`).
- Existing P1 and P2.01 routes keep their URLs, HTTP methods, status codes, success payloads, CSRF/Origin checks, `ETag`/`If-Match` semantics, `Idempotency-Key` behavior, and existing `api_credentials` cursor signing salt (`modora.api_credentials.cursor.v1`).
- A request to `GET /v1/openapi.json` is read-only, touches no database tables or Redis keys, and reveals no secrets, internal hostnames, environment variables, or tenant data.
- `Accept-Language` values such as `ar-EG,ar;q=0.9,en;q=0.8` select Arabic (`ar`); `en-US`, unknown tags, or missing header default to English (`en`).
- Problem Details `type` values use `/errors/<code>` consistently across all `/v1/` modules as specified in `docs/contract-conventions.md` Part A §7.
- A client supplying a valid uppercase UUID or whitespace-padded `Modora-Request-Id` does not match canonical lowercase UUID format; the server safely replaces it with a generated UUIDv4 rather than crashing or echoing arbitrary strings (preventing header injection and log pollution).
- Unknown or unhandled routes under `/v1/`? If a route is not registered in `modora/urls.py`, Django's standard 404 still applies unless handled by middleware; P2.02 focuses on all registered `/v1/` endpoints plus optional scope documentation. (We explicitly keep scope tight: do not rewrite Django's global URL routing.)

## Requirements

- **FR-001** Publish an unauthenticated, read-only `GET /v1/openapi.json` endpoint returning a valid OpenAPI `3.1.0` JSON document (`Content-Type: application/json`) covering every registered `/v1/` route across `identity`, `workspaces`, `api_credentials`, and `openapi`.
- **FR-002** Enforce a single shared `Modora-Request-Id` contract for **all** `/v1/` paths (including `/v1/identity/registrations/*` and `/v1/openapi.json`): echo valid canonical lowercase UUIDs; otherwise generate a UUIDv4. Include the header on every `/v1/` response and mirror it in `request_id` on every error body.
- **FR-003** Standardize every `/v1/` error response on RFC 9457 Problem Details (`application/problem+json`) with all 7 keys always present: `type` (`/errors/<code>`), `title`, `status`, `code`, `detail`, `request_id`, and `errors` (array of `{field, code, message}`, `[]` when empty).
- **FR-004** Localize `title`, `detail`, and `errors[].message` into Arabic (`ar`) or English (`en`) from `Accept-Language`. Include `Vary: Accept-Language` on localized error responses and `/v1/` responses where applicable.
- **FR-005** Provide one shared cursor pagination contract (`{ "next", "previous", "results" }`, `limit` default `25` max `100`, opaque signed `cursor` max length `1024`, default order `(created_at, id)`) reused by `GET /v1/api_credentials` and documented as reusable component schemas in OpenAPI 3.1. Preserve the existing `modora.api_credentials.cursor.v1` signing salt so existing cursors remain valid.
- **FR-006** Add an automated route-coverage drift test that inspects Django's registered URL patterns under `/v1/` and asserts exact 1:1 path and HTTP method coverage with `GET /v1/openapi.json`, plus structural OpenAPI 3.1 validation (version, `info`, `$ref` integrity, required schemas, security schemes).
- **FR-007** Preserve backwards compatibility for all existing P1 and P2.01 success contracts, authentication/authorization rules, rate limits, CSRF/Origin protections, `ETag`/`If-Match` preconditions, `Idempotency-Key` behavior, and `WWW-Authenticate: Bearer` / `Retry-After` / `Allow` headers.
- **FR-008** Add zero new Python or JavaScript runtime dependencies and zero database migrations. Keep `GET /v1/openapi.json` stateless and DB/Redis-independent.

## Invariants & Allowed Transitions

- **Stateless contract document:** `GET /v1/openapi.json` is pure and deterministic; repeated calls return byte-identical JSON for the same codebase version (modulo `Modora-Request-Id` header).
- **Request ID invariant:** Every `/v1/` response header `Modora-Request-Id` is a valid canonical lowercase UUID string. When the response is `application/problem+json`, `body.request_id == response.headers["Modora-Request-Id"]`.
- **Error envelope invariant:** Every `/v1/` error response (4xx/5xx) has `Content-Type: application/problem+json`, `body.status == response.status_code`, `body.type == f"/errors/{body.code}"`, and `isinstance(body.errors, list)`.
- **Pagination invariant:** `len(results) <= limit`, `1 <= limit <= 100`, `next` and `previous` are either `null` or valid absolute URLs preserving `limit` and carrying a signed opaque `cursor`. No unbounded collection endpoint exists under `/v1/`.
- **Transitions:** None. P2.02 introduces no persisted entities or state machines.

## Permissions & Security

| Operation | Authentication | Workspace scope | Outcome rules |
| --- | --- | --- | --- |
| `GET /v1/openapi.json` | None (public contract metadata) | None | Always `200` on valid `GET`; `405` on other methods; `400` on unexpected query params. Never touches DB/Redis or exposes secrets. |
| All existing `/v1/` routes | Unchanged per endpoint (`modora_session` cookie + CSRF + `Origin`, `Authorization: Bearer`, or signed-out identity flow) | Unchanged (`Modora-Workspace` where required, implicit for bearer) | Error shapes unified to Problem Details; auth/RBAC/entitlement status codes unchanged. |

- Error bodies never leak stack traces, SQL, secrets, secret digests, internal filesystem paths, or cross-tenant existence.
- `Modora-Request-Id` validation strictly enforces canonical UUID format (`str(UUID(value)) == value`) to prevent CRLF injection, log forging, or unbounded memory echo.

## Failure Cases

| Case | HTTP | `code` | Notes |
| --- | --- | --- | --- |
| Unsupported method on `/v1/openapi.json` | `405` | `method_not_allowed` | Includes `Allow: GET` header. |
| Unexpected query parameter on `/v1/openapi.json` | `400` | `validation_error` | `errors: [{ "field": "query", "code": "invalid", "message": "..." }]`. |
| Unexpected request body on `/v1/openapi.json` | `400` | `validation_error` | `errors: [{ "field": "body", "code": "invalid", "message": "..." }]`. |
| Invalid `limit`, `cursor`, or unknown query param on paginated endpoint | `400` | `validation_error` | Identifies `limit`, `cursor`, or `query` in `errors[].field`. |
| Unauthenticated, forbidden, not found, conflict, rate limited, unavailable, internal error on `/v1/*` | `401`/`403`/`404`/`409`/`412`/`413`/`415`/`428`/`429`/`500`/`503` | Existing stable `code` | All formatted with unified Problem Details envelope + `request_id` + `errors[]`. |

## Success Criteria

- **SC-001** `GET /v1/openapi.json` returns `200 OK`, `application/json`, OpenAPI `3.1.0`, zero DB/Redis queries, and exact 1:1 path + HTTP method coverage of all registered `/v1/` endpoints (currently 20 paths, 22 operations across `identity`, `workspaces`, `api_credentials`, and `openapi`). Automated drift test fails if any `/v1/` route is added, renamed, or removed without updating the schema.
- **SC-002** Every `/v1/` endpoint (including `/v1/identity/registrations/*` and `/v1/openapi.json`) echoes a valid canonical lowercase UUID `Modora-Request-Id` or generates a UUIDv4 when missing/invalid, and matches `body.request_id` on every error response.
- **SC-003** Every `/v1/` error response across `identity`, `workspaces`, `api_credentials`, and `openapi` returns `Content-Type: application/problem+json` with all 7 keys (`type: "/errors/<code>"`, `title`, `status`, `code`, `detail`, `request_id`, `errors[]`), localized correctly for `Accept-Language: ar` and `en`, with zero internal/secret leakage.
- **SC-004** Shared pagination helper enforces `limit` default `25` max `100`, opaque signed cursor (max length `1024`), `{ "next", "previous", "results" }` envelope, and `400 validation_error` on malformed/out-of-range/cross-workspace cursors, while preserving existing `api_credentials` pagination and P1/P2.01 backwards compatibility. All existing backend verification steps (`bash scripts/verify-backend.sh`) pass with zero new dependencies and zero migrations.

## Dependencies and Assumptions

- Builds on `docs/contract-conventions.md`, ADR 0002, P1.01–P1.05, and P2.01 (`specs/013-workspace-credentials/`).
- No new runtime packages (`drf-spectacular`, `pyyaml`, `jsonschema`, etc.) are added; OpenAPI 3.1 document generation and drift checks use Python 3.12 stdlib + Django URL introspection.
- Downstream features (P2.03 rate limits/retry headers, P2.04 webhooks, P2.06 delivery history, P2.08 external workspace settings) will reuse `modora/api/` helpers and add their paths to `modora/api/openapi.py` in lockstep with the drift test.
- Local/staging reverse proxy routing for `/v1/openapi.json` is optional/separate from the core backend contract; existing `deploy/staging/nginx.conf` privacy boundaries remain intact unless explicitly updated.
