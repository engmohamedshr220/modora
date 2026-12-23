# Browser API Contract for Workspace Settings

## Operations and scope

| Request | Successful response |
| --- | --- |
| `GET /v1/workspaces/owned` | Existing P1.04 discovery response with `workspace` or `null`. Use the owned workspace ID as the scope header for the following calls. |
| `GET /v1/workspaces/current` | `200` with a bare workspace resource and current `ETag`. No query or request body. |
| `PATCH /v1/workspaces/current` | `200` with the committed resource and `ETag`. A no-op returns the current resource and tag. No query. |

The current endpoint requires the `modora_session` cookie and `Modora-Workspace` with one canonical lowercase hyphenated UUID. Use a live session and validate workspace ownership and active owner membership for the supplied UUID. Neither operation refreshes idle expiry. Requests directly to Django that supply `Authorization` are rejected. Private Nginx consumes the reviewer Basic credential and clears it before proxying. Validate the configured host and scheme. GET allows an absent or exact configured Origin. PATCH requires the exact Origin, the existing CSRF cookie and the `X-CSRFToken` obtained with the existing session helper. P1.04 routes keep their existing headers and guards.

Responses for the exact current path carry `Modora-Request-Id`, `Cache-Control: no-store` and `Vary` including `Cookie`, `Accept-Language`, `Modora-Workspace`. Use `Accept-Language` via the existing ar/en locale resolver for problem text. A success body has `id`, `name`, `default_locale`, `currency`, `time_zone`, `created_at` and `updated_at` with the same value formats as the P1.04 resource. Do not include the owner ID or membership ID.

## PATCH request

Send `Content-Type: application/json` and one strong `If-Match` value from the current endpoint. Example ETag syntax is `"workspace-v1:6c2b8f0e-3f7a-4d0c-9a51-0d1f6c9e2a10:2026-12-23T08:30:00Z"`. The timestamp is exactly the `updated_at` in the response, with up to six fractional digits as emitted by the existing timestamp formatter. Treat the tag as opaque in the browser. A weak tag, wildcard, list, or unparseable tag is invalid. A well-formed tag for another workspace never matches.

The body is a UTF-8 JSON object of at most 2048 bytes, with a nonempty subset of `default_locale`, `currency`, `time_zone`. For example:

```json
{"currency":"SAR","time_zone":"Asia/Riyadh"}
```

Reject duplicate keys, unknown fields, any non-object value, non-string field values, unsupported choice values, and an empty object. Domain validation uses the exact values in the [data model](../data-model.md#workspace). A request changes only supplied fields after all validations and the version check pass. The endpoint creates no provisioning receipt and has no `Idempotency-Key` behavior.

## Failures

Use workspace problem details with `type`, `title`, `status`, `code`, `detail`, `request_id` and `errors`. Include `field`, `code`, and localized `message` for each field error. Scope and version errors reveal no settings or current ETag.

| HTTP | Code | Conditions |
| --- | --- | --- |
| 400 | `validation_error` | Absent or malformed scope header, query arguments, GET body, invalid PATCH JSON, shape or values, or invalid tag syntax. Use `modora_workspace`, `body`, `if_match` or the named property in `errors[].field`. Use existing `required` for an absent scope header and `invalid` for the other validation cases. |
| 401 | `authentication_required` | Missing or ineligible session on an otherwise valid transport. |
| 403 | `permission_denied` | Host, scheme, origin, CSRF or credential channel rejection. |
| 404 | `not_found` | Well-formed workspace scope is absent or inaccessible to the account, including missing or inactive ownership membership. Response shape and code are identical across these cases. |
| 405 | `method_not_allowed` | Unsupported method, with `Allow: GET, PATCH` when the request reaches the method guard. |
| 412 | `precondition_failed` | Valid supplied tag differs from the current tag. Ask the owner to reload and review. |
| 413 | `payload_too_large` | PATCH body exceeds 2048 bytes. |
| 415 | `unsupported_media_type` | PATCH is sent with an unsupported content type. |
| 428 | `precondition_required` | PATCH supplied no `If-Match` header. Localized detail asks the client to read current settings and retry with the returned ETag. |
| 429 | `rate_limited` | Settings write budget exhausted. Include a positive `Retry-After`. |
| 503 | `service_unavailable` | Expected identity, database connection, lock or admission dependency failure. Use `Retry-After: 1` on the lock timeout. |
| 500 | `internal_error` | Other unexpected failures. Return sanitized details. |

Middleware can reject invalid CSRF before view dispatch. The view checks method, channel, header and body shape and size, and tag syntax before calling the application. For valid transport, check session and scope before domain validation, write admission, or comparing the tag with the stored version. Compare the parsed tag only after locking and revalidating the scope. PATCH emits no success before commit. The browser reconciles an uncertain write with GET. [Browser UI](browser-ui.md#save-and-recovery)
