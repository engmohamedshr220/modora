# Public booking contract

The base path is `/v1/public/profiles/{slug}`. The published profile resolves authority. Caller-supplied workspace and integration authentication headers are rejected. Every response uses `Cache-Control: no-store`. Read and write admission use separate shared Redis source budgets. Endpoint validation and error bodies follow the existing bilingual problem contract.

| Method and subpath | Contract |
| --- | --- |
| GET `/appointment_booking` | `200 {"allow_guest_booking": true, "approval_required": true}`. The booleans come from the current Customer and Booking policies. The resource is absent when the profile, enablement or module grants no longer permit public booking. No query string or body. |
| GET `/appointment_availability` | Same four query fields and slot response as the private availability read. Only an eligible public triple is accepted. |
| POST `/appointments` | JSON, same-origin CSRF and canonical UUID4 `Idempotency-Key`. Required `service_id`, `provider_id`, `location_id`, offset-aware `starts_at`, `identity` (`account` or `guest`), `full_name` (1–160 characters after normalization). A guest also sends `management_code`, exactly 32 independently random bytes encoded as 64 lowercase hex characters, and optionally `email`. An account uses the verified session email. Account input containing email or a code fails validation. |

A successful create or replay returns 201 with only `id`, `service_id`, `provider_id`, `location_id`, UTC `starts_at` and `ends_at`, IANA `time_zone`, `status`, nullable UTC `approval_expires_at` and `version`. A replay adds `Idempotent-Replayed: true`. It returns the original allocation and outcome before subsequent lifecycle changes, after checking that the requested public path, plan, identity mode, session where required and assignment are still authorized. No contact values, account identifier, customer ID, management code or code digest appear in the response.

| Response | Meaning |
| --- | --- |
| 400 `validation_error` | Invalid field or key. Start must be a future instant on the location's quarter-hour grid. |
| 401 `authentication_required` | Account mode requires a current verified session. |
| 403 `permission_denied` | CSRF failed. |
| 404 `not_found` | Public path, module, policy, guest mode or public assignment unavailable. |
| 409 `booking_conflict` | The slot is unavailable. |
| 409 `booking_identity_unavailable` | The account mode could not select or create an eligible customer under the workspace policy. Keep the error generic. |
| 409 `idempotency_key_reused` | This caller's key was bound to different canonical input. |
| 429 `rate_limited` | Include retry guidance. |
| 503 `service_unavailable` | Admission or transactional database unavailable. |

The private appointment response retains existing fields and allows source `public` for these records. All public mutations use `actor.type=public` with an opaque operation or appointment identifier. The `appointment.created` data keeps the P4.05 allowlist.
