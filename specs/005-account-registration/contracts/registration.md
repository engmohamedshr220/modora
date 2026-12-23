# Browser and Platform API Contract — P1.01

This is the first-party, signed-out flow. Registration provides no session, grants no workspace access and emits no workspace webhooks. These endpoints sit outside the workspace Developer API.

## Browser

`/register` opens the form directly. The home shell links to it. The states are email entry, code and password entry, and confirmation. Use the shell's current English or Arabic locale for the document and for requests. Switching locale preserves email and current step without sending a request. Address correction returns to email entry and discards code and password inputs. Code and password stay in transient form state and are dropped on leaving or completing the flow. Keep the email and editable error guidance during recoverable failures. Use visible labels, natural focus order, accessible status and error announcement, and a directionally isolated code input. Allow paste and password managers. A success confirms verification and ends this flow.

## Operations

All operations use `POST` with `application/json`, exact allowed browser `Origin`, and relative URLs. `Accept-Language` selects `ar` or `en` from the shell with English fallback. The API validates the origin against the configured externally visible origin and permits no cross-origin credential flow. A request with `Authorization` or `Modora-Workspace` is rejected. Cookies confer no authorization and no cookies are set by these actions.

| Path | Body | Caller | Success |
| --- | --- | --- | --- |
| `/v1/identity/registrations/request` | `{ "email": "<address>" }` | Signed-out visitor | `202` with `{ "status": "accepted" }`. Same acknowledgement for new, pending and existing addresses. |
| `/v1/identity/registrations/resend` | `{ "email": "<address>" }` | Signed-out visitor | Same acknowledgement. Shared send cooldown applies to both operations. |
| `/v1/identity/registrations/complete` | `{ "email": "<address>", "code": "<mailbox code>", "password": "<new password>" }` | Visitor with the current code | `201` with `{ "status": "verified" }` after commit. No resource identifier or sensitive value is returned. |

Treat request and resend as one issuance service with operation-specific counters. A visitor may request a fresh code after changing addresses. The protected transactional email uses the language selected at issuance and gives a single copyable code plus its expiry guidance, with no verification URL. The completion response is an action receipt. Repeated completion with the consumed code receives the generic failure.

## Errors and transport

Every application response sends `Modora-Request-Id` and `Cache-Control: no-store`. Application errors use `application/problem+json`, with `type`, `title`, `status`, `code`, `detail`, `request_id` and optional field `errors` per [Modora contract conventions](../../../docs/contract-conventions.md#7-errors). Field errors contain names and stable codes without echoing the input. Localize human-readable messages. The browser also renders safe local fallback text for proxy or transport failures.

| Status | Code | Behavior |
| --- | --- | --- |
| 400 | `validation_error` | Invalid JSON, address, query parameters, unsupported fields, missing fields or bounded input shape. Password policy errors appear only after valid proof for an eligible address and do not consume the code. |
| 400 | `invalid_verification` | Identical body shape and message for incorrect, expired, replaced, consumed, absent or otherwise unusable codes. |
| 403 | `permission_denied` | Missing or untrusted origin or disallowed workspace/authorization headers. |
| 405 | `method_not_allowed` | Any method other than POST. |
| 413 | `payload_too_large` | Body over 8 KiB at the application boundary. The reverse proxy may reject oversized requests before Django. |
| 415 | `unsupported_media_type` | Non-JSON body. |
| 429 | `rate_limited` | Shared quota or cooldown exceeded. Send integer `Retry-After` seconds. |
| 503 | `service_unavailable` | Intake unavailable, mail configuration missing in this environment, or Redis/DB cannot safely admit the action. Send `Retry-After` when known. |
| 500 | `internal_error` | Any unexpected failure, with redacted diagnostics. |

Input bounds apply before expensive validation. The email follows the [canonical rule](../research.md#canonical-email-and-password). The code is 24 case-sensitive URL-safe ASCII characters entered as form data, with optional surrounding paste whitespace removed. The password uses the planned 15–128 character policy. The browser retains no code in URLs, logs, artifacts or browser storage, and never automatically retries these mutations. Redact request bodies and delivery diagnostics from operational records, including transport errors.

## Environment boundary

Vite proxies the identity prefix to the configured loopback backend and preserves the local browser origin. Private staging Nginx authenticates the entire identity prefix before forwarding and removes reviewer Basic credentials and caller-supplied forwarding headers. An authenticated staging smoke can verify the route using the disabled-mail response. Unauthorized staging requests receive the existing 401 challenge before Django. Staging never exposes the backend port.
