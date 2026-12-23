# Browser API — P1.04 Workspace Provisioning

## Common transport

The private routes are exactly `GET /v1/workspaces/owned` and `POST /v1/workspaces`, with no trailing slash or query parameters. Both use the verified platform account behind the `modora_session` cookie. Require the configured host and scheme. Accept no `Authorization` or `Modora-Workspace` header. A same-origin GET may omit `Origin`. POST must carry the configured `Origin`, Django's CSRF cookie and `X-CSRFToken`, obtained from `GET /v1/identity/sessions/csrf`. Keep the existing loopback HTTP development setting.

Private staging consumes the edge Basic reviewer credentials as it does for the identity routes. The app receives no reviewer credentials. Use the same trusted source rewrite and forwarding-header stripping as identity. No Developer API credentials or cross-origin clients are supported.

Every response on these paths includes `Cache-Control: no-store` and `Vary: Cookie, Accept-Language`. Echo a canonical UUID in `Modora-Request-Id` or generate one, and include it as `request_id` in errors. On replay, the response request ID is for the current exchange and the original event retains the original request ID. Localize error text using the existing `Accept-Language` resolver, with the same fallback as identity. Do not log names, cookies, headers containing credentials or retry keys, or body contents.

## Owned workspace read

`GET /v1/workspaces/owned` has no body. For a valid session, return 200 with `{"workspace": null}` when there is no owned workspace, or `{"workspace": <Workspace>}` from the owner-scoped live record. A membership in someone else's workspace has no effect on this result. A missing, expired, revoked or ineligible session returns 401. This passive read does not refresh the session and does not depend on Redis admission.

## Workspace create

`POST /v1/workspaces` requires `application/json`, a UTF-8 body capped at 2048 bytes, and one `Idempotency-Key` header with 1–255 visible ASCII characters (U+0021–U+007E excluding comma). Browser clients generate the key via `crypto.randomUUID()`. Comma-combined or missing values are invalid.

```json
{"name":"Cairo Clinic","default_locale":"en"}
```

### Request normalization

Only `name` and `default_locale` are accepted. Both are required JSON strings. Reject duplicate keys, unknown fields and invalid UTF-8. Normalize the name to NFC and trim Unicode whitespace. Reject empty names, names over 120 Unicode code points after normalization, and names containing control characters (Unicode category Cc), surrogate code points (Cs), or bidi marks U+061C, U+200E–200F, U+202A–202E and U+2066–2069 in the normalized result. Keep internal whitespace and case. Locale is exactly `ar` or `en`. The API checks the request shape. The application calls the domain rule for value validation and normalization.

Build the fingerprint with SHA-256 of UTF-8 bytes for `POST\n/v1/workspaces\n<canonical-json>`. The separators shown as `\n` represent line feeds. Canonical JSON uses the normalized two-field object, sorted keys, no insignificant whitespace and unescaped UTF-8 Unicode. Hash the header value as supplied for receipt lookup. The source and `Accept-Language` are outside the fingerprint.

### Success and retry outcomes

| Case | HTTP | Result |
| --- | --- | --- |
| Valid first create | 201 | Bare `Workspace` object. A workspace, one active owner membership, one event and one receipt commit together. |
| Winning account and key, same normalized input | 201 | Original `Workspace` body with `Idempotent-Replayed: true`. |
| Winning account and key, different valid normalized input | 409 | `idempotency_key_reused`. |
| Same account and key in flight | 409 | `idempotency_in_progress` and `Retry-After: 1`. Pending attempts have no committed fingerprint yet. |
| Different key after ownership established | 409 | `workspace_already_owned`. Use the owned-workspace read. |
| Previous attempt rolled back | 201 on successful retry | No partial state. The same valid key can be submitted again. |

The authenticated account and operation always scope the key. Apply request validation, session authority and write admission before replay. A rate-limited replay can be retried with the same key. Session and CSRF headers are never stored with the original response.

`Workspace` fields are exactly `id` (UUID), `name` (normalized display name), `default_locale` (`ar` or `en`), `currency` (`EGP` at creation), `time_zone` (`Africa/Cairo` at creation), and `created_at` and `updated_at` (RFC 3339 UTC with `Z`). The resource excludes owner identifiers, membership identifiers, credentials and event or receipt details.

## Errors

Use `application/problem+json` with `type` (`/errors/{code}`), `title`, `status`, `code`, `detail`, `request_id` and `errors` (an array, empty by default). Field errors carry `field`, `code` and localized `message`. Supported field codes are `required`, `invalid` and `invalid_length`. Field names are `name`, `default_locale`, `idempotency_key` or `body` for malformed or unexpected shape. Do not echo submitted input.

| HTTP | Code | Handling |
| --- | --- | --- |
| 400 | `validation_error` | Invalid key, query/body on GET, JSON or fields. Correct before resubmitting. |
| 401 | `authentication_required` | Sign in, then reopen Workspace. |
| 403 | `permission_denied` | Wrong origin/host/scheme, unsupported credentials/context, or CSRF rejection. |
| 405 | `method_not_allowed` | Include `Allow` with the only supported method on that path. |
| 409 | `idempotency_in_progress`, `idempotency_key_reused`, `workspace_already_owned` | Follow the outcome table. |
| 413 | `payload_too_large` | Over the request size cap. |
| 415 | `unsupported_media_type` | POST needs JSON. |
| 429 | `rate_limited` | Include `Retry-After` in seconds. Preserve the attempt. |
| 500 | `internal_error` | Preserve the attempt for retry. Avoid exposing internal details. |
| 503 | `service_unavailable` | Dependency failure or lock timeout. Include `Retry-After: 1` for a lock timeout and preserve the attempt. |

[OpenAPI](workspace-provisioning.openapi.yaml) · [UI behavior](browser-ui.md)
