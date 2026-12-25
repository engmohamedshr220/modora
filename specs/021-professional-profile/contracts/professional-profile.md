# API Contract: Professional Profile (`/v1/profile`)

## Authentication Channels
1. **Browser Session**: `modora_session` cookie + `Modora-Workspace: <uuid>` header (+ `X-CSRFToken` on `PATCH`). Requires active `owner` membership.
2. **Workspace API Credential**: `Authorization: Bearer mdc_<token>` over TLS/loopback HTTP (no `modora_session` cookie or `Modora-Workspace` header). Requires `catalog:read` on `GET` and `catalog:write` on `PATCH`.

## `GET /v1/profile`
- **200 OK**:
  - Header: `ETag: "v<version>"`
  - Body:
    ```json
    {
      "id": "uuid",
      "workspace_id": "uuid",
      "slug": "dr-layla",
      "display_name": {"ar": "د. ليلى", "en": "Dr. Layla"},
      "headline": {"en": "Consultant"},
      "bio": {"en": "..."},
      "status": "draft",
      "published_at": null,
      "version": 1,
      "created_at": "2026-12-23T12:00:00Z",
      "updated_at": "2026-12-23T12:00:00Z"
    }
    ```
- **404 `not_found`**: Profile not created yet, or workspace hidden/unauthorized.
- **401 / 403 / 429 / 503**: Standard RFC 9457 `application/problem+json`.

## `PATCH /v1/profile`
- **Headers**:
  - `Content-Type: application/json`
  - `If-Match`: Optional (or `*`) when creating initial draft; required (`"v<version>"`) when profile already exists.
  - `Idempotency-Key`: Optional durable retry key.
- **Body**:
  ```json
  {
    "slug": "dr-layla",
    "display_name": {"ar": "د. ليلى", "en": "Dr. Layla"},
    "headline": {"en": "Consultant"},
    "bio": {"en": "..."}
  }
  ```
  - `slug` and `display_name` are required when creating the initial draft; all four fields are optional on subsequent updates (at least one field required).
  - `status` and `published_at` are rejected with `400 validation_error`.
- **Responses**:
  - **200 OK**: Same JSON shape as `GET /v1/profile` + `ETag: "v<version>"` (+ `Idempotent-Replayed: true` on replay).
  - **400 `validation_error`**: Invalid body, slug, locale object, or unknown fields.
  - **409 `conflict`**: Slug already claimed by another workspace (or `idempotency_in_progress` / `idempotency_key_reused`).
  - **412 `precondition_failed`**: Stale `If-Match` tag.
  - **428 `precondition_required`**: Missing `If-Match` on existing profile.

## Event: `profile.updated`
Emitted inside the same transaction on create or non-noop update:
```json
{
  "object": "professional_profile",
  "id": "uuid",
  "slug": "dr-layla",
  "status": "draft",
  "updated_at": "2026-12-23T12:00:00Z"
}
```
