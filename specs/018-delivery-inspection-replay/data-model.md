# Data Model — Inspect Failures & Replay Authorized Events

**Feature** P2.06 · **Branch** `018-delivery-inspection-replay` · **Date** 2026-12-23 · [Specification](spec.md)

## Database Changes

**None.** Reuses:
- `integrations.WebhookDelivery` (P2.05)
- `integrations.WebhookDeliveryAttempt` (P2.05)
- `integrations.IdempotencyRecord` (P2.03)

## API Response Schemas

### `WebhookDeliverySummary` (list item)

```json
{
  "id": "d1e2f3a4-...",
  "workspace_id": "a1b2c3d4-...",
  "event_id": "6c2b8f0e-...",
  "event_type": "workspace.updated",
  "endpoint_id": "e5f6a7b8-...",
  "endpoint_label": "CRM Sync",
  "status": "exhausted",
  "attempt_count": 5,
  "next_retry_at": null,
  "last_attempt_at": "2026-12-23T14:00:00Z",
  "created_at": "2026-12-23T12:00:00Z",
  "updated_at": "2026-12-23T14:00:00Z"
}
```

### `WebhookDeliveryDetail` (single read)

Same fields as `WebhookDeliverySummary` plus:

```json
{
  "attempts": [
    {
      "attempt_number": 1,
      "started_at": "2026-12-23T12:00:01Z",
      "finished_at": "2026-12-23T12:00:02Z",
      "response_status": 500,
      "error_code": "http_error",
      "duration_ms": 124,
      "request_id": "b3e0c7a2-..."
    }
  ]
}
```
