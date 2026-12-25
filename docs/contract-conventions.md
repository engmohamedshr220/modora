# Contract Conventions

**Status:** Accepted baseline for P1+ features; source spec `specs/001-domain-foundation/`

- [Domain model](domain-model.md)
- [ADR 0002: Domain ownership and contract conventions](decisions/0002-domain-ownership-and-contract-conventions.md)

These conventions apply to dashboard, external client and public operations. Features specify their exact contracts; P2.02 publishes OpenAPI. See [research](../specs/001-domain-foundation/research.md) and [ADR 0002](decisions/0002-domain-ownership-and-contract-conventions.md) for the underlying decisions.

## Part A — Operations

### 1. Channels and one domain path

| Channel | Authentication | Workspace context | Route prefix |
| --- | --- | --- | --- |
| Dashboard (workspace operations) | Server-side session (secure cookie, CSRF) | `Modora-Workspace: <workspace_id>` header, revalidated against an active membership on every workspace request | `/v1/…` |
| External client | API credential (`Authorization: Bearer <secret>`) | Implicit: the credential is bound to one workspace | `/v1/…` |
| Public visitor | None (rate limited) | Resolved from a published profile | `/v1/public/…` |

- Every channel calls the same application services, scoped selectors and transaction rules. No channel may contain business rules of its own.
- For a workspace operation, the API layer resolves **actor → workspace → effective authority** before calling the service. Effective authority = actor permissions ∩ workspace entitlements ∩ branch/department scope.
- Platform account operations such as registration and verification use the identity flow. Workspace provisioning (P1.04) uses an authenticated user's session and platform eligibility checks. It requires no `Modora-Workspace` header or existing membership. It creates the workspace and its owner membership together, after which workspace operations use the resolved membership or a workspace credential.

### 2. Authorization outcomes

| Situation | Response |
| --- | --- |
| No valid credentials or session, or it has expired or been revoked | `401 authentication_required` |
| Resource is in another workspace, outside the actor's readable scope, or does not exist | `404 not_found` (identical response; never confirms existence) |
| Resource is visible, but the actor lacks the permission for this action | `403 permission_denied` |
| Workspace lacks the module entitlement or has reached a plan limit | `403 entitlement_required` / `403 plan_limit_reached` |

Permissions use the vocabulary `<resource>:<action>`, where the action is `read`, `write`, or a named transition declared by a feature (for example `appointments:confirm`). Credential scopes use the same strings.

### 3. Resources and URLs

- Resources are plural `snake_case` nouns: `/v1/appointments`, `/v1/appointments/{id}`.
- Reads use `GET`. Creates use `POST` on the collection. Updates to fields the actor may change use `PATCH`.
- **State changes are explicit actions**: `POST /v1/appointments/{id}/confirm`. A `status` field is never writable through `PATCH`, so every transition goes through a guarded service.
- `/v1/workspaces/current` addresses the caller's workspace.
- Secrets and tokens never appear in URLs or query strings.

### 4. Identifiers and field formats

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

### 5. Requests and responses

- Request and response bodies are JSON (`application/json`). Errors use `application/problem+json`. Request body size is capped per endpoint.
- A single resource is returned as a bare object. Creates return `201` with the created resource.
- Every response carries a `Modora-Request-Id` header. A client-supplied valid ID is echoed back; otherwise the server generates one. The same ID appears in errors and logs.
- A success response is sent only after the business transaction has committed.

### 6. Pagination, filtering and sorting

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

### 7. Errors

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

### 8. Idempotency

| Rule | Behavior |
| --- | --- |
| Where required | Critical creates and transitions declared by the feature: workspace provisioning, appointment and capacity reservation, hold release, checkout, refund. Optional elsewhere. |
| Header | `Idempotency-Key: <client-generated string, max 255 characters>` |
| Scope | Unique per (workspace, caller identity, operation, key) for workspace operations. Provisioning uses (authenticated user, operation, key) on the platform, including retries after the workspace exists. |
| Fingerprint | SHA-256 of method + route + canonical JSON body |
| Same key, same fingerprint, completed | Return the original status and body with `Idempotent-Replayed: true`. No new side effects. |
| Same key, still executing | `409 idempotency_in_progress` |
| Same key, different fingerprint | `409 idempotency_key_reused`. No mutation. |
| Retention | At least 24 hours. Final value set in P2.03. |

Distinct keys for genuinely different bookings by the same customer are allowed. Idempotency never blocks repeat business.

### 9. State transitions and consistency

- Each transition is a named action whose allowed prior states are checked under the same lock or conditional update as the write.
- Invalid prior state returns `409 invalid_state_transition` with the current state in `detail`. A lost race returns `409` and does not overwrite the other change.
- A failed operation leaves **no partial business change** and records **no event**. A successful write commits its changes and the events for its business transitions together (see [event conventions](#part-b--events-and-webhook-delivery)).
- External HTTP calls, email and gateway requests never happen while database locks are held.

### 10. Rate limits and resource bounds

- Limits are shared across instances per user, workspace, API credential and anonymous IP, scaled to the risk of each operation. Public booking, authentication and checkout are stricter.
- `429` responses include `Retry-After`. Limit values are measured and documented in P2.03.

### 11. Versioning and deprecation

- The major version is in the path (`/v1`). Additive changes are non-breaking: new optional request fields, response fields, endpoints, error codes or extensible enum values. Clients must ignore unknown response fields.
- Breaking changes require a new major version, with a documented deprecation period and changelog entry.

### 12. Worked examples (SC-004)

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

## Part B — Events and webhook delivery

### 1. What an event is

- An event is an immutable record of **one committed business transition** in one workspace.
- The owning service calls the `integrations` module's `record_event` service **inside the same database transaction** as the change. Each committed business transition records one event. A transaction with multiple transitions may record multiple events. For example, creating a customer and their appointment together records `customer.created` and `appointment.created`. A rollback leaves none of those events.
- Reads never emit events. Failed operations never emit events.
- Event records are retained as delivery history and are replayable by authorized actors (P2.06).

### 2. Naming

- `type` = `<resource>.<past_tense_verb>`, where the resource is the singular API resource name in `snake_case`. Examples: `appointment.confirmed`, `capacity_booking.expired`, `customer.updated`, `workspace.updated`.
- One event type per distinct transition. Use `x.updated` only for field changes that are not a named state transition.

#### Initial event families (replace the proposed names in the roadmap table)

| Resource | Event types |
| --- | --- |
| Workspace and team | `workspace.created`, `workspace.updated`, `membership.activated`, `membership.revoked` |
| Profile and catalog | `profile.published`, `profile.unpublished`, `location.created`, `location.updated`, `service.created`, `service.updated`, `provider.assigned`, `provider.unassigned` |
| Customers | `customer.created`, `customer.updated` |
| Scheduling | `schedule.updated`, `schedule_exception.created`, `schedule_exception.updated`, `booking_policy.updated`, `appointment_buffer.updated` |
| Appointments | `appointment.created`, `appointment.confirmed`, `appointment.declined`, `appointment.rescheduled`, `appointment.cancelled`, `appointment.checked_in`, `appointment.completed`, `appointment.no_show` |
| Capacity | `capacity_booking.held`, `capacity_booking.confirmed`, `capacity_booking.expired`, `capacity_booking.cancelled`, `occurrence.capacity_changed` |
| Payments and billing (P10) | `payment.succeeded`, `payment.failed`, `payment.refunded`, `billing_record.issued` |

Feature specs add the types they need, following the same rule.

### 3. Envelope

```json
{
  "id": "6c2b8f0e-3f7a-4d0c-9a51-0d1f6c9e2a10",
  "type": "appointment.confirmed",
  "version": 1,
  "occurred_at": "2027-01-10T08:30:00Z",
  "workspace_id": "a7d4…",
  "request_id": "b3e0c7a2-…",
  "actor": { "type": "member", "id": "e19f…" },
  "data": {
    "object": "appointment",
    "id": "2f1c…",
    "status": "confirmed",
    "previous_status": "requested",
    "updated_at": "2027-01-10T08:30:00Z"
  }
}
```

| Field | Meaning |
| --- | --- |
| `id` | Stable event identity, the same across every retry and replay. Receivers deduplicate on it. |
| `type`, `version` | Event type and its integer schema version |
| `occurred_at` | Commit-time instant of the change (UTC) |
| `workspace_id` | Owning workspace. Always equal to the subscriber's workspace. |
| `request_id` | Correlates with the API request that caused the change; `null` for system jobs |
| `actor.type` | `member`, `api_credential`, `public`, or `system` (for example, hold expiry) |
| `data` | Minimal snapshot: `object`, `id`, the state and fields relevant to the transition, `updated_at` |

#### Minimal payload rules

- Include identifiers, state, and the timestamps needed to act on or order the change.
- **Exclude** personal contact details, free-text notes, secrets, payment instrument data, and any clinical or legal content. Receivers fetch details through the API with their own credential, so authorization is applied again.
- Never include data the subscriber's credential could not read.

### 4. Versioning

- Adding fields to `data` is non-breaking. Receivers must ignore unknown fields.
- Removing or renaming a field, or changing its meaning or type, increments `version` for that type. The migration window and dual emission are defined in P2.05.

### 5. Delivery semantics

A delivery tracks one event sent to one endpoint. An attempt is one send within that delivery and has its own outcome. Retries and authorized replays add attempts without creating another event.

| Property | Convention |
| --- | --- |
| Guarantee | Sends happen **after commit** and may be repeated. Successful receipt is possible on multiple attempts or on none if retries exhaust. |
| Order | Not guaranteed. Receivers compare `data.updated_at` or re-read the resource through the API to reconcile. |
| Success | Any `2xx` within the delivery timeout |
| Failure | Timeout, connection error, redirect (not followed) or non-`2xx`. Retried with bounded exponential backoff. |
| Exhaustion | If the final allowed attempt fails, the delivery is marked `exhausted`, shown in delivery history, and can be replayed manually |
| Replay | Schedules a new attempt on the delivery with the **same** event `id` and payload. Previous attempt outcomes remain in history. |
| Independence | Each endpoint has its own delivery records. One failing endpoint does not block others. |

Timeouts, attempt counts, backoff and endpoint auto-disable rules are set in P2.05 with measured values.

### 6. Signing and verification

- Every delivery carries `Modora-Event-Id`, `Modora-Event-Type`, and `Modora-Signature: t=<unix_seconds>,v1=<hex HMAC-SHA256(signing_secret, "<t>.<raw_body>")>`.
- Receivers verify the signature over the **raw** body using a constant-time comparison, and reject timestamps outside a tolerance window (default 5 minutes).
- During secret rotation, both the old and new secrets sign and multiple `v1=` values may appear, for a bounded period.
- The exact header format is confirmed in P2.04. These semantics are fixed: the signature is timestamped, HMAC-SHA256, computed over the raw body, and supports rotation.

### 7. Subscriptions and destination safety

- An endpoint subscribes only to event types allowed by the creating actor's permissions and the workspace's entitlements. An event about a resource the subscription cannot read is not delivered.
- Production destinations must use HTTPS. Destinations resolving to private, loopback, link-local or metadata addresses are rejected at registration and at delivery time. Redirects are not followed.
- Signing secrets are generated server-side, shown once, stored encrypted and never logged.

### 8. Worked examples (SC-004)

| Case | Business transaction | Event outcome |
| --- | --- | --- |
| Owner confirms a `requested` appointment | Commits `requested` → `confirmed` | One `appointment.confirmed` with a new stable `id`, delivered after commit to each subscribed endpoint |
| Receiver returns `500` on the first attempt | No business change | The same event `id` is retried. The receiver deduplicates if an earlier attempt was actually processed. |
| Client confirms a `cancelled` appointment | Rolled back with `409 invalid_state_transition` | None |
| Reschedule conflicts with another booking | Rolled back with `409 booking_conflict`; original interval kept | None |
