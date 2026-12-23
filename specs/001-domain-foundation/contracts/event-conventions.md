# Contract Conventions: Events and Webhook Delivery

> Superseded by [published documentation](../../../docs/contract-conventions.md) — edit the published docs, not this draft.

**Feature**: `001-domain-foundation` | **Status**: Draft, binding for P1+ feature specs once published to `docs/contract-conventions.md`

These conventions fix the **semantics** of events and deliveries. P2.04–P2.06 implement subscriptions, signing, retries and replay, and finalize numeric values. Decisions are justified in [research.md](../research.md) (R13, R14, R17).

## 1. What an event is

- An event is an immutable record of **one committed business transition** in one workspace.
- The owning service records it by calling the `integrations` module's `record_event` service **inside the same database transaction** as the change. A rollback leaves no event. A commit always leaves exactly one.
- Reads never emit events. Failed operations never emit events.
- Event records are retained as delivery history and are replayable by authorized actors (P2.06).

## 2. Naming

- `type` = `<resource>.<past_tense_verb>`, where the resource is the singular API resource name in `snake_case`. Examples: `appointment.confirmed`, `capacity_booking.expired`, `customer.updated`, `workspace.updated`.
- One event type per distinct transition. Use `x.updated` only for field changes that are not a named state transition.

### Initial event families (replace the proposed names in the roadmap table)

| Resource | Event types |
| --- | --- |
| Workspace and team | `workspace.created`, `workspace.updated`, `membership.activated`, `membership.revoked` |
| Profile and catalog | `profile.published`, `profile.unpublished`, `location.created`, `location.updated`, `service.created`, `service.updated`, `provider.assigned`, `provider.unassigned` |
| Customers | `customer.created`, `customer.updated` |
| Scheduling | `schedule.updated`, `schedule_exception.created` |
| Appointments | `appointment.created`, `appointment.confirmed`, `appointment.declined`, `appointment.rescheduled`, `appointment.cancelled`, `appointment.checked_in`, `appointment.completed`, `appointment.no_show` |
| Capacity | `capacity_booking.held`, `capacity_booking.confirmed`, `capacity_booking.expired`, `capacity_booking.cancelled`, `occurrence.capacity_changed` |
| Payments and billing (P10) | `payment.succeeded`, `payment.failed`, `payment.refunded`, `billing_record.issued` |

Feature specs add the types they need, following the same rule.

## 3. Envelope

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

### Minimal payload rules

- Include identifiers, state, and the timestamps needed to act on or order the change.
- **Exclude** personal contact details, free-text notes, secrets, payment instrument data, and any clinical or legal content. Receivers fetch details through the API with their own credential, so authorization is applied again.
- Never include data the subscriber's credential could not read.

## 4. Versioning

- Adding fields to `data` is non-breaking. Receivers must ignore unknown fields.
- Removing or renaming a field, or changing its meaning or type, increments `version` for that type. The migration window and dual emission are defined in P2.05.

## 5. Delivery semantics

| Property | Convention |
| --- | --- |
| Guarantee | At least once, **after commit**. Duplicates are possible. |
| Order | Not guaranteed. Receivers compare `data.updated_at` or re-read the resource through the API to reconcile. |
| Success | Any `2xx` within the delivery timeout |
| Failure | Timeout, connection error, redirect (not followed) or non-`2xx`. Retried with bounded exponential backoff. |
| Exhaustion | After the bounded attempt schedule, the delivery is marked `exhausted`, shown in delivery history, and can be replayed manually |
| Replay | Re-delivers the **same** event `id` and payload, as a new delivery attempt |
| Independence | Each endpoint has its own delivery records. One failing endpoint does not block others. |

Timeouts, attempt counts, backoff and endpoint auto-disable rules are set in P2.05 with measured values.

## 6. Signing and verification

- Every delivery carries `Modora-Event-Id`, `Modora-Event-Type`, and `Modora-Signature: t=<unix_seconds>,v1=<hex HMAC-SHA256(signing_secret, "<t>.<raw_body>")>`.
- Receivers verify the signature over the **raw** body using a constant-time comparison, and reject timestamps outside a tolerance window (default 5 minutes).
- During secret rotation, both the old and new secrets sign and multiple `v1=` values may appear, for a bounded period.
- The exact header format is confirmed in P2.04. These semantics are fixed: the signature is timestamped, HMAC-SHA256, computed over the raw body, and supports rotation.

## 7. Subscriptions and destination safety

- An endpoint subscribes only to event types allowed by the creating actor's permissions and the workspace's entitlements. An event about a resource the subscription cannot read is not delivered.
- Production destinations must use HTTPS. Destinations resolving to private, loopback, link-local or metadata addresses are rejected at registration and at delivery time. Redirects are not followed.
- Signing secrets are generated server-side, shown once, stored encrypted and never logged.

## 8. Worked examples (SC-004)

| Case | Business transaction | Event outcome |
| --- | --- | --- |
| Owner confirms a `requested` appointment | Commits `requested` → `confirmed` | One `appointment.confirmed` with a new stable `id`, delivered after commit to each subscribed endpoint |
| Receiver returns `500` on the first attempt | No business change | The same event `id` is retried. The receiver deduplicates if an earlier attempt was actually processed. |
| Client confirms a `cancelled` appointment | Rolled back with `409 invalid_state_transition` | None |
| Reschedule conflicts with another booking | Rolled back with `409 booking_conflict`; original interval kept | None |
