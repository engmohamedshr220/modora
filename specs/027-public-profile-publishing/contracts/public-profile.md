# API Contract: Public Profile Publishing

## `GET /v1/profile/preview`
- **200 OK**: `{profile: {id, slug, display_name, headline, bio, status, published_at, updated_at}, locations: [...], services: [...], providers: [{id, display_name, assignments: [{service_id, location_id}]}]}`.
- **404 `not_found`**: No profile created yet or unauthorized.

## `POST /v1/profile/publish`
- **Headers**: Optional `Idempotency-Key`.
- **200 OK**: `ProfileRecord` + `ETag: "v<version>"` (+ `Idempotent-Replayed: true`).
- **403 `entitlement_required`**: `professional_profile` module not enabled.
- **400 `validation_error`**: Missing active public location or service (or invalid slug/display_name).
- **409 `invalid_state_transition`**: Already published.

## `POST /v1/profile/unpublish`
- **Headers**: Optional `Idempotency-Key`.
- **200 OK**: `ProfileRecord` + `ETag: "v<version>"` (+ `Idempotent-Replayed: true`).
- **409 `invalid_state_transition`**: Already draft.

## `GET /v1/public/profiles/{slug}`
- **Unauthenticated** (fail-closed IP rate limit).
- **200 OK**: Same offering shape as `/v1/profile/preview` (no `workspace_id`, `version`, `membership_id`, `notes`, or customer data).
- **404 `not_found`**: Draft, unpublished, invalid slug, or unknown slug.
