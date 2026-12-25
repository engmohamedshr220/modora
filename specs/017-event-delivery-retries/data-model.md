# Data Model — Persist Committed Events & Retry Signed Deliveries

**Feature** P2.05 · **Branch** `017-event-delivery-retries` · **Date** 2026-12-23 · [Specification](spec.md)

## Migration

`apps/integrations/migrations/0005_webhook_deliveries.py` (additive, starts empty).

## Model 1: `WebhookDelivery` (`apps/integrations/models.py`)

| Field | Type | Null | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `UUIDField` (PK) | No | `uuid.uuid4`, `editable=False` |
| `workspace` | `ForeignKey("workspaces.Workspace", on_delete=PROTECT)` | No | Tenant scope |
| `event` | `ForeignKey(Event, on_delete=PROTECT, related_name="deliveries")` | No | Immutable event |
| `endpoint` | `ForeignKey(WebhookEndpoint, on_delete=PROTECT, related_name="deliveries")` | No | Destination endpoint |
| `status` | `CharField(max_length=16)` | No | `"pending"`, `"delivering"`, `"succeeded"`, `"exhausted"` |
| `attempt_count` | `PositiveIntegerField` | No | Default `0` |
| `next_retry_at` | `DateTimeField` | Yes | Due instant while `pending`; `NULL` when terminal |
| `last_attempt_at` | `DateTimeField` | Yes | Updated when claimed/finished |
| `created_at` | `DateTimeField` | No | UTC |
| `updated_at` | `DateTimeField` | No | UTC |

Constraints & Indexes:
- `webhook_delivery_unique_event_endpoint`: `UniqueConstraint(fields=["event", "endpoint"])`
- `webhook_delivery_valid_status`: `CheckConstraint(status__in=["pending", "delivering", "succeeded", "exhausted"])`
- `webhook_delivery_due_idx`: `Index(fields=["status", "next_retry_at", "id"])` (outbox sweep)
- `webhook_delivery_workspace_order_idx`: `Index(fields=["workspace", "created_at", "id"])` (P2.06 history pagination)

## Model 2: `WebhookDeliveryAttempt` (`apps/integrations/models.py`)

| Field | Type | Null | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `UUIDField` (PK) | No | `uuid.uuid4`, `editable=False` |
| `delivery` | `ForeignKey(WebhookDelivery, on_delete=PROTECT, related_name="attempts")` | No | Parent delivery |
| `attempt_number` | `PositiveIntegerField` | No | 1-indexed sequential number |
| `started_at` | `DateTimeField` | No | UTC |
| `finished_at` | `DateTimeField` | No | UTC |
| `response_status` | `PositiveSmallIntegerField` | Yes | HTTP status code if received; `NULL` on network/SSRF/secret error |
| `error_code` | `CharField(max_length=32)` | Yes | `NULL` on `2xx` success; stable error code otherwise |
| `duration_ms` | `PositiveIntegerField` | No | Elapsed milliseconds |
| `request_id` | `UUIDField` | Yes | Correlation ID from originating event/replay |

Constraints & Indexes:
- `webhook_attempt_unique_number`: `UniqueConstraint(fields=["delivery", "attempt_number"])`
- `webhook_attempt_positive_number`: `CheckConstraint(attempt_number__gt=0)`
- `webhook_attempt_delivery_idx`: `Index(fields=["delivery", "attempt_number"])`
