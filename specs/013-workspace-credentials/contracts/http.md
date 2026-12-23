# HTTP Contract — Workspace API Credentials

## Routes and authority

| Method and path | Authority and input | Successful result |
| --- | --- | --- |
| `GET /v1/api_credentials` | Browser session, active owner, `Modora-Workspace`. Optional `limit` and `cursor`. | `200` with `{next, previous, results}` of metadata. |
| `POST /v1/api_credentials` | Same owner, browser CSRF, required `Idempotency-Key`, JSON object with exactly `label` and `scopes`. | `201` with metadata and `secret`. Exact replay is `200` with metadata and `secret: null`. |
| `POST /v1/api_credentials/{id}/rotate` | Same owner, browser CSRF, required `Idempotency-Key`, JSON `{}`. | `201` with replacement metadata and `secret`. Exact replay is `200` with metadata and `secret: null`. |
| `POST /v1/api_credentials/{id}/revoke` | Same owner, browser CSRF, JSON `{}`. | `200` with metadata. An already inactive target yields its existing metadata. |
| `GET /v1/api_credentials/self` | One `Authorization: Bearer <secret>` header. No browser session or workspace override. | `200` with its own metadata. |

**Metadata fields.** `id`, `workspace_id`, `label`, `scopes`, `status`, `created_at`, `updated_at`, `expires_at`, `revoked_at`. IDs use canonical UUID strings, times use RFC 3339 UTC with `Z`, and `revoked_at` is null until revoked. Scope order is lexicographic. Status is `active`, `expired` or `revoked`. Only issue and rotation responses include the `secret` field. Replays include `Idempotent-Replayed: true` and the current result metadata.

## Input and pagination

- Label uses NFC normalization and trimming, 1–80 Unicode characters after normalization, with control and format characters and embedded Modora credential-shaped tokens rejected. Scope input is a JSON array of one or two distinct exact strings from `workspace_settings:read` and `workspace_settings:write`. Reject duplicate scope values, non-strings and unknown fields. Auth decisions use the canonical values.
- Keys contain 1–255 visible ASCII characters without spaces. Canonical fingerprints use the method, concrete route including target ID, and normalized JSON inputs. The request correlation ID does not participate. An issue key and a rotation key are scoped independently. Revoke is naturally idempotent.
- Cap mutation bodies at 8192 bytes and reject duplicate JSON keys. All routes except the list reject query parameters. GET requests reject bodies. Route IDs are canonical UUIDs. Wrong methods return `405` with `Allow`.
- List accepts a single integer `limit` from 1 to 100, default 25, and one signed opaque `cursor` of at most 1024 characters. Sort ascending by `(created_at, id)`, using exclusive bounds. Cursor includes workspace UUID, direction, timestamp and credential UUID. Read a backwards page in descending order then reverse it for the response. Fetch at most `limit + 1` records plus a scoped existence check in the opposite direction when needed. Links are absolute and preserve limit. Invalid or wrong-workspace cursors return `400`. Terminal links are null.
- Self-inspection accepts Bearer with case-insensitive scheme and one ASCII space, followed by a token matching `mdc_[A-Za-z0-9_-]{43}`. Reject duplicates or combined authorization values. Reject a supplied `Modora-Workspace` header with `400` and a mixed browser session cookie with `403`. Do not use cookies for bearer authentication.

## Errors and headers

| Situation | Response |
| --- | --- |
| Missing, malformed, invalid, expired, or revoked bearer credential, or absent/invalid owner session on management | `401 authentication_required`. On self-inspection include `WWW-Authenticate: Bearer`. |
| Browser origin or CSRF denial, bearer input on a management route, or mixed session on self-inspection | `403 permission_denied` |
| Inaccessible workspace or credential within the management flow, including nonexistent target | `404 not_found` with the same generic detail |
| Unrecognized input, malformed header or body, unknown scope or invalid cursor | `400 validation_error` with field identifiers but no input echoes |
| Reuse of issue or rotation key with a different fingerprint | `409 idempotency_key_reused` |
| Rotate an expired or revoked target with a fresh key | `409 invalid_state_transition` |
| Large payload or non-JSON content type for mutation | `413 payload_too_large` or `415 unsupported_media_type` |
| Budget exhausted or a required dependency is unavailable | `429 rate_limited` with `Retry-After`, or sanitized `503 service_unavailable` |

Use the existing Problem Details shape and language negotiation for browser errors. Supply `Modora-Request-Id` and `Cache-Control: no-store` on every response, including errors. Vary on `Cookie, Accept-Language, Modora-Workspace` for management and `Authorization, Accept-Language` for self-inspection. Use HTTPS, with the existing explicitly enabled loopback HTTP exception for local development. Browser mutations enforce the existing trusted origin and CSRF checks. Never echo the secret or verifier in errors, logs or diagnostics.

## Local and private staging routing

The Vite development proxy forwards `/v1/api_credentials` to the loopback backend. Keep the private reviewer Nginx shell under its existing Basic authentication. Proxy management paths with the reviewer Authorization header stripped and the trusted source header replaced. Return 404 for self-inspection on that private shell. Verify bearer use directly through the isolated local Django environment until the sandbox channel is defined. This route exclusion does not change the Django self-inspection contract.
