# Contract — Versioned OpenAPI, Error & Pagination

**Feature** P2.02 · **Branch** `014-openapi-contracts` · **Base** `/v1`

## 1. OpenAPI Endpoint

- **Route:** `GET /v1/openapi.json`
- **Auth:** None (public contract metadata; read-only; no DB/Redis access).
- **Query params:** None allowed. Any query parameter returns `400 validation_error` (`field: "query"`).
- **Request body:** None allowed. Non-empty body returns `400 validation_error` (`field: "body"`).
- **Allowed methods:** `GET` only. Other methods return `405 method_not_allowed` with `Allow: GET`.
- **Success response:** `200 OK`, `Content-Type: application/json`, `Modora-Request-Id: <uuid>`, `Cache-Control: no-cache`, `Vary: Accept-Language`.
- **Document version:** OpenAPI `3.1.0`.

## 2. `Modora-Request-Id` Header Contract

Applies to **every** `/v1/` response (success and error), including `/v1/identity/registrations/*` and `/v1/openapi.json`.

- **Accepted client header:** Canonical lowercase RFC 4122 UUID matching `str(UUID(value)) == value`.
- **When valid:** Echo the exact value in response header `Modora-Request-Id`.
- **When absent or invalid:** Generate a fresh `str(uuid.uuid4())` and return it in `Modora-Request-Id`.
- **On errors:** `body.request_id` MUST equal the response `Modora-Request-Id` header.

## 3. RFC 9457 Problem Details Contract (`application/problem+json`)

Every `/v1/` error response returns `Content-Type: application/problem+json` with all 7 keys always present:

```json
{
  "type": "/errors/validation_error",
  "title": "Check the submitted fields.",
  "status": 400,
  "code": "validation_error",
  "detail": "Check the submitted fields.",
  "request_id": "b3e0c7a2-1f4e-4b7a-9c8d-0a1b2c3d4e5f",
  "errors": [
    {
      "field": "limit",
      "code": "invalid",
      "message": "Enter a valid value."
    }
  ]
}
```

### Localization (`Accept-Language`)
- Parse the primary language tag (before first `,` and `;`, lowercase, before `-`).
- `ar` → Arabic (`ar`) for `title`, `detail`, and `errors[].message`.
- Anything else (including missing header) → English (`en`).

### Standard Error Registry

| HTTP | `code` | Extra headers |
| --- | --- | --- |
| 400 | `validation_error` | — |
| 400 | `invalid_verification` | — |
| 400 | `invalid_recovery_code` | — |
| 400 | `password_confirmation_mismatch` | — |
| 400 | `invalid_recovery_password` | — |
| 401 | `authentication_required` | `WWW-Authenticate: Bearer` on `/v1/api_credentials/self` |
| 401 | `invalid_credentials` | — |
| 403 | `permission_denied` | — |
| 404 | `not_found` | — |
| 405 | `method_not_allowed` | `Allow: <methods>` |
| 409 | `session_already_active` | — |
| 409 | `workspace_already_owned` | — |
| 409 | `idempotency_in_progress` | `Retry-After: 1` |
| 409 | `idempotency_key_reused` | — |
| 409 | `invalid_state_transition` | — |
| 412 | `precondition_failed` | — |
| 413 | `payload_too_large` | — |
| 415 | `unsupported_media_type` | — |
| 428 | `precondition_required` | — |
| 429 | `rate_limited` | `Retry-After: <seconds>` |
| 500 | `internal_error` | — |
| 503 | `service_unavailable` | `Retry-After: <seconds>` when known |

### Privacy & Security
- Never include stack traces, SQL, secrets, verifiers, internal paths, or cross-tenant resource existence.

## 4. Cursor Pagination Contract

Applies to all `/v1/` collection endpoints (currently `GET /v1/api_credentials`).

- **Query parameters:**
  - `limit`: optional, digits only (`[0-9]{1,3}`), range `1..100`, default `25`. Duplicate or out-of-range values → `400 validation_error` (`field: "limit"`).
  - `cursor`: optional opaque signed string, max length `1024`, bound to the owning workspace and direction (`next` / `previous`). Malformed, tampered, or cross-workspace cursors → `400 validation_error` (`field: "cursor"`).
  - Any other query parameter → `400 validation_error` (`field: "query"`).
- **Default ordering:** `(created_at, id)` ascending.
- **Response envelope:**
  ```json
  {
    "next": "https://api.example/v1/api_credentials?limit=25&cursor=...",
    "previous": null,
    "results": []
  }
  ```
- **Backwards compatibility:** `api_credentials` keeps salt `modora.api_credentials.cursor.v1`.

## 5. Complete Covered `/v1/` Route Inventory (20 paths, 22 operations)

| Path | Method(s) | Tag | Auth / Scope |
| --- | --- | --- | --- |
| `/v1/openapi.json` | `GET` | `meta` | Public |
| `/v1/identity/registrations/request` | `POST` | `identity` | Signed-out + `Origin` |
| `/v1/identity/registrations/resend` | `POST` | `identity` | Signed-out + `Origin` |
| `/v1/identity/registrations/complete` | `POST` | `identity` | Signed-out + `Origin` |
| `/v1/identity/recovery/request` | `POST` | `identity` | Signed-out + `Origin` + CSRF |
| `/v1/identity/recovery/resend` | `POST` | `identity` | Signed-out + `Origin` + CSRF |
| `/v1/identity/recovery/complete` | `POST` | `identity` | Signed-out + `Origin` + CSRF |
| `/v1/identity/sessions/csrf` | `GET` | `identity` | `Origin` |
| `/v1/identity/sessions` | `POST` | `identity` | `Origin` + CSRF |
| `/v1/identity/sessions/current` | `GET` | `identity` | Session cookie |
| `/v1/identity/sessions/current/activity` | `POST` | `identity` | Session cookie + `Origin` + CSRF |
| `/v1/identity/sessions/current/revoke` | `POST` | `identity` | Session cookie + `Origin` + CSRF |
| `/v1/identity/sessions/revoke-all` | `POST` | `identity` | Session cookie + `Origin` + CSRF |
| `/v1/workspaces` | `POST` | `workspaces` | Session + `Origin` + CSRF + `Idempotency-Key` |
| `/v1/workspaces/owned` | `GET` | `workspaces` | Session cookie |
| `/v1/workspaces/current` | `GET`, `PATCH` | `workspaces` | Session + `Modora-Workspace` (+ `Origin` + CSRF + `If-Match` on `PATCH`) |
| `/v1/api_credentials` | `GET`, `POST` | `api_credentials` | Session + `Modora-Workspace` (paginated `GET`; `Origin` + CSRF + `Idempotency-Key` on `POST`) |
| `/v1/api_credentials/self` | `GET` | `api_credentials` | Bearer `mdc_...` (no session, no `Modora-Workspace`) |
| `/v1/api_credentials/{id}/rotate` | `POST` | `api_credentials` | Session + `Modora-Workspace` + `Origin` + CSRF + `Idempotency-Key` |
| `/v1/api_credentials/{id}/revoke` | `POST` | `api_credentials` | Session + `Modora-Workspace` + `Origin` + CSRF |
