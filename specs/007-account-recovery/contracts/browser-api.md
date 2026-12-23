# Browser Contract — P1.03 Recover Account Access

## Browser operations

| Method and path | Request | Success |
| --- | --- | --- |
| `GET /v1/identity/sessions/csrf` | Existing same-origin bootstrap | Existing `200 {"csrf_token":"…"}` for use in `X-CSRFToken`. |
| `POST /v1/identity/recovery/request` | `{"email":"person@example.test"}` | `202 {"status":"accepted"}` with the same acknowledgement for all account states. |
| `POST /v1/identity/recovery/resend` | Same as request | Same acknowledgement. An accepted eligible request supersedes any previous code. |
| `POST /v1/identity/recovery/complete` | `{"email":"person@example.test","code":"…","password":"…","password_confirmation":"…"}` | `200 {"status":"password_reset"}` after commit. Normal sign-in is the next action. |

Use same-origin credentials, `Content-Type: application/json`, `Accept-Language` and `X-CSRFToken`. Use the existing configured HTTPS origin and approved loopback HTTP mode. Reject missing or mismatched `Origin`, invalid Host or scheme, invalid CSRF proof, and any `Authorization` or `Modora-Workspace` header reaching Django. No role or session cookie grants recovery authority. Recovery responses never create, revoke by cookie alone, or replace a browser session cookie. Account-scoped database revocation removes authority regardless of cookie state.

Use the existing 8,192-byte cap and strict exact-key string object parser. Reject query parameters, missing or unknown fields, duplicate keys, non-strings and invalid UTF-8. Email has a 254-character transport cap, code 64, and each password entry 256 before registration policy. Empty code within these bounds goes through ordinary code rejection. Password policy validation, including empty-password rejection, follows valid proof. Strip surrounding whitespace from the code only, then require `r_` followed by 24 URL-safe characters. Email and password normalization follow the existing Identity rules. Reject operational errors without exposing submitted values or exception details.

All responses under the recovery prefix use `Cache-Control: no-store`, `Vary: Cookie, Accept-Language` and `Modora-Request-Id`. Use the existing problem object (`type`, `title`, `status`, `code`, `detail`, `request_id`) in `application/problem+json`. Use Arabic if the existing locale parser selects `ar`, and English otherwise. Codes below select UI messages. [OpenAPI](account-recovery.openapi.yaml)

| HTTP | Problem code | Meaning |
| --- | --- | --- |
| 400 | `validation_error` | Invalid request envelope or email. |
| 400 | `invalid_recovery_code` | Incorrect, expired, superseded, consumed, wrong-account or wrong-purpose code, missing challenge, or ineligible account. Use one message per locale. |
| 400 | `password_confirmation_mismatch` | Proof is still current. Normalized password fields differ. |
| 400 | `invalid_recovery_password` | Proof is still current. The password fails registration policy or equals the current password. |
| 403 | `permission_denied` | An origin, CSRF or platform-only guard rejects the request. |
| 405 | `method_not_allowed` | Include `Allow: POST`. |
| 413 | `payload_too_large` | The encoded body exceeds the byte cap. |
| 415 | `unsupported_media_type` | JSON is required. |
| 429 | `rate_limited` | Include integer `Retry-After` in seconds. Budget and guidance apply uniformly to account states. |
| 503 | `service_unavailable` | Shared admission, required recovery configuration or persistence unavailable. Use one localized recovery availability message. |
| 500 | `internal_error` | Redacted unexpected failure. Roll back any incomplete write. |

## Page and email behavior

- `/sign-in` links to `/recover-account`. The page starts with email entry, moves to code and password entry after the generic acknowledgement, and offers return to `/sign-in` after success. Use the selected language at the start of each action for the associated email.
- Request and resend success say a code may arrive if the address is eligible. Provide options to check the inbox, edit the address or request another code after the 60-second cooldown. A 429 response replaces the local wait with the server guidance. Completion limits apply to the submit action and preserve the visitor's step. Show recoverable messages for transport and service failures.
- Form and cooldown state live in the mounted page. Disable duplicate submission during pending work, ignore stale results after changing address or leaving the page and clear the code and both password fields on address correction or success. A language switch preserves the step and email without a request. Keep secrets out of URLs, storage, analytics, logs, page snapshots and test artifacts. Password entry supports paste and `autocomplete="new-password"`. Use semantic form labels, status announcements, visible focus and RTL/LTR layouts.
- Code email includes the recovery code, expiry and guidance for unsolicited requests. Confirmation email is scheduled on successful reset, uses the completion locale, includes the reset time in UTC and asks the recipient to reply to the configured support inbox if the reset was unexpected. Set `Reply-To` accordingly. Include zero credentials or codes in the confirmation and no workspace identifiers in either email.
