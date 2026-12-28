# API Contract: Case Tasks and Deadlines (P12.03)

All endpoints are dual-channel (`Session` with `Modora-Workspace` + CSRF/Origin on writes, or `Bearer` token). All responses include `Modora-Request-Id` and `Cache-Control: no-store`.

## 1. `GET /v1/cases/{id}/tasks`
- **Scope / Permission**: `legal_tasks:read`.
- **Query Params**: `limit` (`1..50`, default `20`), `cursor`, `status` (`todo|in_progress|completed|cancelled`), `priority` (`low|normal|high|urgent`).
- **200 OK**:
```json
{
  "items": [
    {
      "id": "uuid",
      "case_id": "uuid",
      "case_number": "CASE-2026-000001",
      "title": "File response brief",
      "description": "Submit signed response to court clerk",
      "priority": "high",
      "status": "todo",
      "due_at": "2026-12-30T15:00:00Z",
      "assignee_account_id": "uuid-or-null",
      "completed_at": null,
      "version": 1,
      "created_at": "2026-12-27T12:30:00Z",
      "updated_at": "2026-12-27T12:30:00Z"
    }
  ],
  "next_cursor": "opaque-or-null"
}
```

## 2. `POST /v1/cases/{id}/tasks`
- **Scope / Permission**: `legal_tasks:write`.
- **Headers**: Optional `Idempotency-Key` (`1..128` printable ASCII chars).
- **Request Body**:
```json
{
  "title": "File response brief",
  "description": "Submit signed response to court clerk",
  "priority": "high",
  "due_at": "2026-12-30T15:00:00Z",
  "assignee_account_id": "uuid-or-null"
}
```
- **201 Created** (headers: `ETag: "1"`, `Location: /v1/case_tasks/{task_id}`, `Idempotent-Replayed: true` on replay): returns CaseTask object.
- **Errors**: `400 validation_error`, `403 permission_denied` / `entitlement_required`, `404 not_found`, `409 invalid_state_transition` (archived case) / `idempotency_key_reused`, `429 rate_limited`.

## 3. `GET /v1/case_tasks` (Workspace Deadline Queue)
- **Scope / Permission**: `legal_tasks:read`.
- **Query Params**:
  - `limit` (`1..50`, default `20`)
  - `cursor` (signed opaque cursor)
  - `status` (`todo|in_progress|completed|cancelled`)
  - `priority` (`low|normal|high|urgent`)
  - `assigned_to_me` (`true|false`; `true` requires session caller, rejects API credential with `400 validation_error`)
  - `due_before` (ISO-8601 UTC timestamp)
  - `overdue` (`true|false`; when `true`, returns open `todo`/`in_progress` tasks with `due_at < now`)
- **Ordering**: `due_at ASC NULLS LAST, created_at ASC, id ASC`.
- **200 OK**: `{"items": [CaseTask, ...], "next_cursor": "opaque-or-null"}`.

## 4. `GET /v1/case_tasks/{task_id}`
- **Scope / Permission**: `legal_tasks:read`.
- **200 OK** (header: `ETag: "<version>"`): returns CaseTask object.
- **Errors**: `404 not_found` (unknown, cross-tenant, or parent case outside `ActorScope`).

## 5. `PATCH /v1/case_tasks/{task_id}`
- **Scope / Permission**: `legal_tasks:write`.
- **Headers**: `If-Match: "<version>"` (required).
- **Request Body** (partial; at least one field): `title`, `description`, `priority`, `due_at`, `assignee_account_id`.
- **200 OK** (header: `ETag: "<new_version>"`): returns updated CaseTask object.
- **Errors**: `400 validation_error`, `404 not_found`, `409 invalid_state_transition` (if `completed`/`cancelled`), `412 precondition_failed`, `428 precondition_required`.

## 6. `POST /v1/case_tasks/{task_id}/{action}` (`start`, `complete`, `cancel`)
- **Scope / Permission**: `legal_tasks:write`.
- **Headers**: `If-Match: "<version>"` (required). Optional `Idempotency-Key`. Empty body.
- **Allowed Transitions**:
  - `start`: `todo -> in_progress`
  - `complete`: `todo | in_progress -> completed` (sets `completed_at = now`)
  - `cancel`: `todo | in_progress -> cancelled`
- **200 OK** (header: `ETag: "<new_version>"`): returns updated CaseTask object.
- **Errors**: `404 not_found`, `409 invalid_state_transition`, `412 precondition_failed`, `428 precondition_required`.
- **Privacy Guarantee**: `case_task.*` audit entries and webhook events contain ONLY `case_id`, `task_id`, `status`, `priority`, `version`, `actor_type`. Never `title` or `description`.
