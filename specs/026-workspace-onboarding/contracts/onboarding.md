# API Contract: Workspace Onboarding (`/v1/onboarding`)

## `GET /v1/onboarding`
- **200 OK**: `{id: uuid|null, workspace_id, status, current_step, selected_modules, draft_payload, confirmed_at, version, created_at, updated_at}` + `ETag: "v<version>"` (`"v0"` when unsaved).

## `PATCH /v1/onboarding`
- **Headers**: Optional `If-Match` when `version == 0` (or `*`), required `"v<version>"` when `version > 0`; optional `Idempotency-Key`.
- **Body**: `{current_step?, selected_modules?, draft_payload?}`
- **200 OK**: Updated record + `ETag: "v<version>"`.
- **409 `invalid_state_transition`**: If `status == "confirmed"`.

## `POST /v1/onboarding/confirm`
- **Headers**: Optional `Idempotency-Key`.
- **Body**: `{}` or `{selected_modules?}`
- **200 OK**: Confirmed record + `ETag: "v<version>"` (+ `Idempotent-Replayed: true` on replay).
- **409 `invalid_state_transition`**: If already `confirmed` (unless replayed with same `Idempotency-Key`).

## Event: `onboarding.confirmed`
```json
{
  "object": "workspace_onboarding",
  "id": "uuid",
  "status": "confirmed",
  "selected_modules": ["professional_profile", "service_catalog"],
  "updated_at": "2026-12-23T12:00:00Z"
}
```
