# API Contract: Cases and Parties (P12.01)

All endpoints are dual-channel:
- **Session**: Cookie `modora_session`, `Modora-Workspace: <uuid>`, `Origin` + `X-CSRFToken` on writes.
- **Bearer**: `Authorization: Bearer mdc_...` (HTTPS or loopback dev; rejects mixed Cookie or `Modora-Workspace`).
- All responses include `Modora-Request-Id` and `Cache-Control: no-store`.

## 1. `GET /v1/cases`
- **Scope / Permission**: `legal_cases:read`.
- **Query Params**: `limit` (`1..50`, default `20`), `cursor` (signed opaque cursor), `status` (`open|in_progress|on_hold|closed|archived`), `case_type`, `lead_account_id` (UUID).
- **200 OK**:
```json
{
  "items": [
    {
      "id": "uuid",
      "case_number": "CASE-2026-000001",
      "title": "Acme v. Globex",
      "case_type": "litigation",
      "status": "open",
      "summary": "Commercial contract dispute",
      "branch_id": null,
      "department_id": null,
      "lead_account_id": "uuid-or-null",
      "opened_at": "2026-12-27T12:00:00Z",
      "closed_at": null,
      "version": 1,
      "created_at": "2026-12-27T12:00:00Z",
      "updated_at": "2026-12-27T12:00:00Z"
    }
  ],
  "next_cursor": "opaque-or-null"
}
```

## 2. `POST /v1/cases`
- **Scope / Permission**: `legal_cases:write`.
- **Headers**: `Idempotency-Key` (required, `1..128` printable ASCII chars).
- **Request Body**:
```json
{
  "title": "Acme v. Globex",
  "case_type": "litigation",
  "summary": "Commercial contract dispute",
  "branch_id": null,
  "department_id": null,
  "lead_account_id": null
}
```
- **201 Created** (headers: `ETag: "1"`, `Location: /v1/cases/{id}`, `Idempotent-Replayed: true` on replay): returns Case object.
- **Errors**: `400 validation_error`, `403 permission_denied` / `entitlement_required`, `409 idempotency_key_reused` / `idempotency_in_progress`, `429 rate_limited`.

## 3. `GET /v1/cases/{id}`
- **Scope / Permission**: `legal_cases:read`.
- **200 OK** (header: `ETag: "<version>"`): returns Case object.
- **Errors**: `404 not_found` (unknown, cross-tenant, or out-of-`ActorScope`).

## 4. `PATCH /v1/cases/{id}`
- **Scope / Permission**: `legal_cases:write`.
- **Headers**: `If-Match: "<version>"` (required).
- **Request Body** (partial; at least one field): `title`, `case_type`, `summary`, `lead_account_id`, `branch_id`, `department_id`.
- **200 OK** (header: `ETag: "<new_version>"`): returns updated Case object.
- **Errors**: `400 validation_error`, `404 not_found`, `409 invalid_state_transition` (if `archived`), `412 precondition_failed`, `428 precondition_required`.

## 5. `POST /v1/cases/{id}/{action}` (`start`, `hold`, `close`, `reopen`, `archive`)
- **Scope / Permission**: `legal_cases:write`.
- **Headers**: `If-Match: "<version>"` (required). Optional `Idempotency-Key`. Empty body.
- **Allowed Transitions**:
  - `start`: `open | on_hold -> in_progress`
  - `hold`: `open | in_progress -> on_hold`
  - `close`: `open | in_progress | on_hold -> closed` (sets `closed_at`)
  - `reopen`: `closed -> open` (clears `closed_at`)
  - `archive`: `open | in_progress | on_hold | closed -> archived`
- **200 OK** (header: `ETag: "<new_version>"`): returns updated Case object.
- **Errors**: `404 not_found`, `409 invalid_state_transition`, `412 precondition_failed`, `428 precondition_required`.

## 6. Case Parties (`/v1/cases/{id}/parties`, `/v1/cases/{id}/parties/{party_id}`)
- `GET /v1/cases/{id}/parties` (`legal_cases:read`): returns `{"items": [CaseParty, ...]}` ordered by `created_at, id`.
- `POST /v1/cases/{id}/parties` (`legal_cases:write`, optional `Idempotency-Key`):
  - Body: `{"party_role": "client|opposing|witness|counsel|other", "display_name": "Jane Doe", "customer_id": null, "contact_email": "", "contact_phone": ""}`.
  - Returns `201 Created` with CaseParty object. Rejects `archived` case with `409 invalid_state_transition`.
- `PATCH /v1/cases/{id}/parties/{party_id}` (`legal_cases:write`): partial update of `party_role`, `display_name`, `customer_id`, `contact_email`, `contact_phone`. Returns `200 OK`.
- `DELETE /v1/cases/{id}/parties/{party_id}` (`legal_cases:write`): removes party, returns `204 No Content`.
- **Privacy Guarantee**: `case.*` and `case_party.*` audit entries and webhook events contain ONLY opaque IDs (`case_id`, `case_number`, `status`, `version`, `party_id`, `party_role`, `actor_type`). Never `title`, `summary`, `display_name`, `contact_email`, or `contact_phone`.
