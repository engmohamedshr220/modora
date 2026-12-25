# Data Model — Versioned OpenAPI, Error & Pagination Contracts

**Feature** P2.02 · **Branch** `014-openapi-contracts` · **Date** 2026-12-23 · [Specification](spec.md)

## Database Changes

**None.** P2.02 introduces no new database tables, columns, indexes, constraints, or migrations.

## Contract Schemas

### 1. `ProblemDetail` (`application/problem+json`)

RFC 9457 Problem Details object with Modora extensions:

| Field | Type | Required | Constraints / Example |
| --- | --- | --- | --- |
| `type` | `string` | Yes | Always `"/errors/<code>"`, e.g. `"/errors/validation_error"` |
| `title` | `string` | Yes | Short localized summary (`ar` or `en`) |
| `status` | `integer` | Yes | HTTP status code matching the response status (400–599) |
| `code` | `string` | Yes | Stable lowercase `snake_case` contract code |
| `detail` | `string` | Yes | Human-readable localized message (`ar` or `en`) |
| `request_id` | `string` (`uuid`) | Yes | Canonical lowercase UUID matching `Modora-Request-Id` header |
| `errors` | `array<FieldError>` | Yes | Empty array `[]` when no field-specific errors exist |

### 2. `FieldError`

| Field | Type | Required | Constraints / Example |
| --- | --- | --- | --- |
| `field` | `string` | Yes | Field or parameter name in `snake_case` (e.g., `"limit"`, `"cursor"`, `"modora_workspace"`, `"idempotency_key"`, `"if_match"`, `"query"`, `"body"`) |
| `code` | `string` | Yes | Stable machine-readable reason code (e.g., `"required"`, `"invalid"`, `"invalid_length"`) |
| `message` | `string` | Yes | Localized human-readable reason (`ar` or `en`) |

### 3. `CursorPage<T>` (`application/json`)

Generic bounded collection envelope:

| Field | Type | Required | Constraints |
| --- | --- | --- | --- |
| `next` | `string (uri) \| null` | Yes | Absolute URL to the next page preserving `limit` and opaque `cursor`, or `null` |
| `previous` | `string (uri) \| null` | Yes | Absolute URL to the previous page preserving `limit` and opaque `cursor`, or `null` |
| `results` | `array<T>` | Yes | Items ordered by `(created_at, id)` ascending (unless endpoint declares otherwise); `0 <= len(results) <= limit` |

Query parameters:
- `limit`: optional integer string matching `[0-9]{1,3}`, range `1..100`, default `25`.
- `cursor`: optional opaque signed string, max length `1024`, bound to the owning workspace and direction (`next` / `previous`).

### 4. `OpenAPIDocument` (OpenAPI `3.1.0`)

Top-level structure returned by `GET /v1/openapi.json`:

| Field | Value / Rule |
| --- | --- |
| `openapi` | `"3.1.0"` |
| `info` | `{ "title": "Modora API", "version": "1.0.0", "description": "..." }` |
| `servers` | `[{ "url": "/" }]` (relative so document is environment-neutral and leaks no internal hostnames) |
| `tags` | `identity`, `workspaces`, `api_credentials`, `meta` |
| `paths` | Exact 1:1 mapping of all registered `/v1/` routes (Django `<str:identifier>` normalized to `{id}`) |
| `components.securitySchemes` | `platformSession` (cookie `modora_session`), `workspaceCredential` (HTTP Bearer `mdc_...`), `csrfToken` (header `X-CSRFToken`) |
| `components.parameters` | `ModoraRequestId`, `AcceptLanguage`, `ModoraWorkspace`, `IdempotencyKey`, `IfMatch`, `PaginationLimit`, `PaginationCursor` |
| `components.headers` | `ModoraRequestId`, `ETag`, `RetryAfter`, `IdempotentReplayed`, `Allow`, `WwwAuthenticate` |
| `components.schemas` | `ProblemDetail`, `FieldError`, `CursorPage`, `ApiCredential`, `ApiCredentialIssued`, `ApiCredentialPage`, `Workspace`, `WorkspaceSettings`, `SessionInfo`, `StatusResponse`, plus request body schemas for every `POST`/`PATCH` route |
| `components.responses` | Reusable `ValidationError` (400), `AuthenticationRequired` (401), `PermissionDenied` (403), `NotFound` (404), `MethodNotAllowed` (405), `Conflict` (409), `PreconditionFailed` (412), `PayloadTooLarge` (413), `UnsupportedMediaType` (415), `PreconditionRequired` (428), `RateLimited` (429), `InternalError` (500), `ServiceUnavailable` (503) |
