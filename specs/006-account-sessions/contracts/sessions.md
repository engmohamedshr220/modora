# Browser and Platform API Contract — P1.02

## Browser routes

| Route | Behavior |
| --- | --- |
| `/` | Keep the existing language switch and registration link. Add a localized sign-in link. |
| `/register` | Keep registration signed-out. The verification confirmation links to `/sign-in` and retains its home link. |
| `/sign-in` | Render labeled email and password fields, allow paste and password managers, and preserve the email on recoverable failures. An authorized current-session response leads to `/account`. A successful sign-in clears the password and navigates to `/account`. |
| `/account` | Gate rendering on a successful current-session read. Display the caller's registered email and the three actions **Stay signed in**, **Sign out**, and **Sign out everywhere**. Confirm the last action in a keyboard-operable confirmation with Cancel and Confirm. A definitive `401` returns to `/sign-in` with safe localized guidance. A temporary failure hides private data and offers Retry. |

Use the saved shell locale, document direction and route-specific titles. Use `autocomplete="username"` and `autocomplete="current-password"` for sign-in. Keep credentials and CSRF tokens out of URLs, persistent browser storage and logs. At direct entry, page restoration including back/forward cache, and return from a hidden tab, revalidate current session without touching activity. Hide the previous account data during revalidation. Schedule one passive check at the earlier server deadline using the response's server time. Cancel prior requests and timeouts when superseded. Browser timers cannot award access. Only the successful **Stay signed in** action extends inactivity. Never automatically retry a mutation. Disable duplicate submissions while a mutation is pending. After confirmed sign-out, clear in-memory private state and navigate to a fixed sign-in path. Preserve visible, accessible feedback on failure.

## API operations

Use relative same-origin requests with `credentials: "same-origin"`, `cache: "no-store"` and `Accept-Language: ar` or `en`. Action receipts have no public session ID. Use `POST` with `application/json`. The three action subroutes require an exact empty JSON object `{}`.

| Method and path | Body or authority | Successful result |
| --- | --- | --- |
| GET `/v1/identity/sessions/csrf` | No session required | `200` with `{ "csrf_token": "<masked token>" }` and Django's CSRF cookie. Creates no platform session. |
| POST `/v1/identity/sessions` | `{ "email": "<address>", "password": "<password>" }` | `201` with `{ "status": "signed_in" }` and a new platform cookie after commit. Rotates the CSRF cookie. |
| GET `/v1/identity/sessions/current` | Live platform cookie | `200` with `{ "account": { "email": "<registered address>" }, "idle_expires_at": "<UTC instant>", "absolute_expires_at": "<UTC instant>", "server_time": "<UTC instant>" }`. Reads only. |
| POST `/v1/identity/sessions/current/activity` | Live platform cookie | `200` with the same shape as current status, using the accepted activity timestamp for the new idle deadline. |
| POST `/v1/identity/sessions/current/revoke` | Cookie if available | `204` with an empty body and platform cookie expiration after the storage operation. Missing, expired and already revoked sessions are accepted as signed out. |
| POST `/v1/identity/sessions/revoke-all` | Live platform cookie | `204` with an empty body and platform cookie expiration after all of the caller's sessions are invalidated. |

A validly signed-in browser submitting login receives `409 session_already_active` and keeps its existing session. The browser rechecks current status before opening the account page. Revocation derives target scope exclusively from the current credential. No endpoint accepts an account ID, session ID, workspace selector or redirect target.

## Transport and cookies

- Use `REGISTRATION_ORIGIN` as the deployment's shared externally visible identity origin. Check exact configured host and scheme on these routes. Every mutation requires the exact `Origin` and a valid Django `X-CSRFToken` header. A GET may omit `Origin`. If supplied, the origin must match. Reject `Authorization` and `Modora-Workspace` headers. Do not enable CORS or accept caller forwarding metadata.
- Require HTTPS by default. Allow plain HTTP only when `PLATFORM_SESSION_ALLOW_LOOPBACK_HTTP=1` and the configured identity origin is HTTP with host exactly `localhost`, `127.0.0.1` or `[::1]`. The local origin checks still apply. The private staging proxy consumes reviewer Basic Auth and strips that header upstream, while preserving host and trusted source. No public listener or new deployment is part of the feature.
- Use a host-only `modora_session` cookie at path `/` with `HttpOnly`, `SameSite=Lax` and `Secure` except in the explicit HTTP loopback profile. It is a browser-session cookie, with lifetime enforced separately in PostgreSQL. Keep the Django operational session cookie independent. Delete the platform cookie with matching host scope and path. Never include its value in response JSON, logs, or UI state.
- Use Django's CSRF cookie at path `/` with `HttpOnly`, `SameSite=Lax` and equivalent `Secure` settings. Fetch a fresh masked token from the bootstrap before each manual mutation. On successful sign-in rotate the CSRF secret with Django. A concurrent rotation may reject an in-flight action, which a user can retry after another bootstrap.
- Reject query parameters, request bodies on GET, duplicate JSON keys, unknown or missing fields, non-string login values and requests larger than 8 KiB. Accept an email of at most 254 raw characters and password of at most 256 raw characters, both nonempty. Canonicalize email under P1.01 and normalize the password with NFC without trimming it. Do not apply registration's password creation rules during sign-in.
- Every response from these routes, including empty success and CSRF failure, sends `Modora-Request-Id` and `Cache-Control: no-store`. Reuse an incoming canonical UUID request ID or generate a new UUID. Vary on Cookie for cookie-dependent responses. Use RFC 3339 UTC timestamps with `Z`.

## Errors

Use localized `application/problem+json` with `type`, `title`, `status`, `code`, `detail`, `request_id` and safe field errors when appropriate. Default to English. Response bodies and diagnostics never echo request content, email, password, tokens or dependency errors. The account email appears only in successful authorized status or activity responses. [Modora errors](../../../docs/contract-conventions.md#7-errors)

| Status and code | Behavior |
| --- | --- |
| `400 validation_error` | Invalid input, JSON shape, email formatting or unsupported query parameters. |
| `401 invalid_credentials` | Identical text and error shape for incorrect password, unknown, pending, inactive or unusable credentials. Only the request ID differs for the same locale. |
| `401 authentication_required` | No valid current session for an operation that requires it. |
| `403 permission_denied` | Failed host, origin, credential-header or CSRF checks. Django's CSRF reason remains private. |
| `405 method_not_allowed` | Method outside the route's contract. Include the route-specific `Allow` header. |
| `409 session_already_active` | A caller already has a live platform session. |
| `413 payload_too_large` | The application detected an oversized request. A proxy can reject it earlier. |
| `415 unsupported_media_type` | POST body lacks the JSON media type. |
| `429 rate_limited` | Shared sign-in limit exceeded. Include positive integer `Retry-After` seconds. |
| `503 service_unavailable` | PostgreSQL or the shared sign-in limiter cannot safely perform the operation. |
| `500 internal_error` | Unexpected failure with redacted diagnostics. |
