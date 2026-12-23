# Contract Conventions: Operations

> Superseded by [published documentation](../../../docs/contract-conventions.md) — edit the published docs, not this draft.

**Feature**: `001-domain-foundation` | **Status**: Draft, binding for P1+ feature specs once published to `docs/contract-conventions.md`

These conventions apply to every operation exposed to the dashboard, external clients and public visitors. Feature specs define the exact resources, fields, permissions and errors. P2.02 publishes the machine-readable OpenAPI. Decisions are justified in [research.md](../research.md) (R7–R15).

## 1. Channels and one domain path

| Channel | Authentication | Workspace context | Route prefix |
| --- | --- | --- | --- |
| Dashboard | Server-side session (secure cookie, CSRF) | `Modora-Workspace: <workspace_id>` header, revalidated against an active membership on every request | `/v1/…` |
| External client | API credential (`Authorization: Bearer <secret>`) | Implicit: the credential is bound to one workspace | `/v1/…` |
| Public visitor | None (rate limited) | Resolved from a published profile | `/v1/public/…` |

- Every channel calls the same application services, scoped selectors and transaction rules. No channel may contain business rules of its own.
- Before calling a service, the API layer resolves **actor → workspace → effective authority**. Effective authority = actor permissions ∩ workspace entitlements ∩ branch/department scope.

## 2. Authorization outcomes

| Situation | Response |
| --- | --- |
| No valid credentials or session, or it has expired or been revoked | `401 authentication_required` |
| Resource is in another workspace, outside the actor's readable scope, or does not exist | `404 not_found` (identical response; never confirms existence) |
| Resource is visible, but the actor lacks the permission for this action | `403 permission_denied` |
| Workspace lacks the module entitlement or has reached a plan limit | `403 entitlement_required` / `403 plan_limit_reached` |

Permissions use the vocabulary `<resource>:<action>`, where the action is `read`, `write`, or a named transition declared by a feature (for example `appointments:confirm`). Credential scopes use the same strings.

## 3. Resources and URLs

- Resources are plural `snake_case` nouns: `/v1/appointments`, `/v1/appointments/{id}`.
- Reads use `GET`. Creates use `POST` on the collection. Updates to fields the actor may change use `PATCH`.
- **State changes are explicit actions**: `POST /v1/appointments/{id}/confirm`. A `status` field is never writable through `PATCH`, so every transition goes through a guarded service.
- `/v1/workspaces/current` addresses the caller's workspace.
- Secrets and tokens never appear in URLs or query strings.

## 4. Identifiers and field formats

| Kind | Convention | Example |
| --- | --- | --- |
| Identifier | Opaque UUID string in `id`; references are named `<name>_id` | `"provider_id": "2f1c…"` |
| Field names | `snake_case` | `start_at` |
| Instant | RFC 3339 UTC with `Z` | `"2027-01-10T08:30:00Z"` |
| Wall-clock time | `HH:MM` plus the owning location's IANA `time_zone` | `"09:00"`, `"Africa/Cairo"` |
| Date | ISO 8601 | `"2027-01-10"` |
| Money | Decimal string plus ISO 4217 currency | `{"amount": "300.00", "currency": "EGP"}` |
| Duration | Integer with a unit suffix | `"duration_minutes": 20` |
| Localizable text | Object keyed by language; at least one value | `{"ar": "كشف", "en": "Consultation"}` |
| Enumerations | Lowercase `snake_case`; documented as extensible unless stated otherwise | `"confirmed"` |
| Absent values | Field present with `null`; never omitted inconsistently | `"branch_id": null` |

Every resource includes `id`, `created_at` and `updated_at`.

## 5. Requests and responses

- Request and response bodies are JSON (`application/json`). Errors use `application/problem+json`. Request body size is capped per endpoint.
- A single resource is returned as a bare object. Creates return `201` with the created resource.
- Every response carries a `Modora-Request-Id` header. A client-supplied valid ID is echoed back; otherwise the server generates one. The same ID appears in errors and logs.
- A success response is sent only after the business transaction has committed.

## 6. Pagination, filtering and sorting

```json
{
  "next": "https://api.example/v1/appointments?cursor=cD0yMDI3…",
  "previous": null,
  "results": [ { "id": "…" } ]
}
```

- Every collection uses cursor pagination with `limit` (default 25, maximum 100) and an opaque `cursor`. There are no unbounded collection endpoints.
- Filters are allow-listed per endpoint and backed by indexed queries. Date-range filters require both bounds and a maximum span defined by the feature.
- The default order is (`created_at`, `id`). Other orders must be declared by the endpoint.

## 7. Errors

RFC 9457 Problem Details with Modora extensions:

```json
{
  "type": "/errors/invalid_state_transition",
  "title": "Invalid state transition",
  "status": 409,
  "code": "invalid_state_transition",
  "detail": "Appointment cannot be confirmed from status 'cancelled'.",
  "request_id": "b3e0c7a2-…",
  "errors": []
}
```

| Category | HTTP | `code` | Retry? |
| --- | --- | --- | --- |
| Malformed or invalid input | 400 | `validation_error` (with `errors[]`: `field`, `code`, `message`) | No, fix the request |
| Unauthenticated | 401 | `authentication_required` | After re-authentication |
| Not permitted | 403 | `permission_denied`, `entitlement_required`, `plan_limit_reached` | No |
| Not found or not visible | 404 | `not_found` | No |
| Business conflict | 409 | `invalid_state_transition`, `booking_conflict`, `capacity_exhausted`, `conflict` | After re-reading state |
| Idempotency | 409 | `idempotency_in_progress` (retry later), `idempotency_key_reused` (do not retry) | As indicated |
| Payload too large | 413 | `payload_too_large` | No |
| Rate limited | 429 | `rate_limited`, with a `Retry-After` header | After `Retry-After` |
| Unexpected server error | 500 | `internal_error` | With the same idempotency key |
| Dependency unavailable | 503 | `service_unavailable`, with `Retry-After` when known | With the same idempotency key |

- `code` values are stable and part of the contract. `title` and `detail` are human-readable and may be localized according to `Accept-Language` (`ar`, `en`).
- Errors never reveal another workspace's records, internal stack traces, SQL, secrets or the existence of hidden resources.
- Domain exceptions are transport-neutral and are mapped to these codes only at the API boundary.

## 8. Idempotency

| Rule | Behavior |
| --- | --- |
| Where required | Critical creates and transitions declared by the feature: workspace provisioning, appointment and capacity reservation, hold release, checkout, refund. Optional elsewhere. |
| Header | `Idempotency-Key: <client-generated string, max 255 characters>` |
| Scope | Unique per (workspace, caller identity, operation, key) |
| Fingerprint | SHA-256 of method + route + canonical JSON body |
| Same key, same fingerprint, completed | Return the original status and body with `Idempotent-Replayed: true`. No new side effects. |
| Same key, still executing | `409 idempotency_in_progress` |
| Same key, different fingerprint | `409 idempotency_key_reused`. No mutation. |
| Retention | At least 24 hours. Final value set in P2.03. |

Distinct keys for genuinely different bookings by the same customer are allowed. Idempotency never blocks repeat business.

## 9. State transitions and consistency

- Each transition is a named action whose allowed prior states are checked under the same lock or conditional update as the write.
- Invalid prior state returns `409 invalid_state_transition` with the current state in `detail`. A lost race returns `409` and does not overwrite the other change.
- A failed operation leaves **no partial business change** and records **no event**. A successful operation commits the change and its event together (see [event-conventions.md](./event-conventions.md)).
- External HTTP calls, email and gateway requests never happen while database locks are held.

## 10. Rate limits and resource bounds

- Limits are shared across instances per user, workspace, API credential and anonymous IP, scaled to the risk of each operation. Public booking, authentication and checkout are stricter.
- `429` responses include `Retry-After`. Limit values are measured and documented in P2.03.

## 11. Versioning and deprecation

- The major version is in the path (`/v1`). Additive changes are non-breaking: new optional request fields, response fields, endpoints, error codes or extensible enum values. Clients must ignore unknown response fields.
- Breaking changes require a new major version, with a documented deprecation period and changelog entry.

## 12. Worked examples (SC-004)

**Success** — an owner confirms a requested appointment.

| Aspect | Result |
| --- | --- |
| Request | `POST /v1/appointments/{id}/confirm` with session and `Modora-Workspace` header |
| Actor scope | Active owner membership; `appointments:confirm`; `appointment_booking` entitled; appointment in workspace |
| State result | `requested` → `confirmed`, committed |
| Response | `200` with the appointment (`"status": "confirmed"`) |
| Event | `appointment.confirmed` recorded in the same transaction and delivered after commit |

**Failure** — an external client tries to confirm an appointment the customer already cancelled.

| Aspect | Result |
| --- | --- |
| Request | `POST /v1/appointments/{id}/confirm` with an API credential scoped `appointments:confirm` |
| Actor scope | Credential bound to the workspace; scope and entitlement pass |
| State result | Guarded check finds `cancelled`; transaction makes no change |
| Response | `409 invalid_state_transition` problem details with `request_id` |
| Event | None |

**Failure, cross-tenant** — the same credential requests an appointment ID that belongs to another workspace. The response is `404 not_found`, identical to a nonexistent ID. No state change and no event.
