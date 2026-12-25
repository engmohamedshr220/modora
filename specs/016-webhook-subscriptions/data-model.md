# Data Model — Webhook Endpoint Subscriptions & Signing Secrets

**Feature** P2.04 · **Branch** `016-webhook-subscriptions` · **Date** 2026-12-23 · [Specification](spec.md)

## Migration

`apps/integrations/migrations/0004_webhook_endpoints.py` (additive, starts empty).

## Model 1: `WebhookEndpoint` (`apps/integrations/models.py`)

| Field | Type | Null | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `UUIDField` (PK) | No | `uuid.uuid4`, `editable=False` |
| `workspace` | `ForeignKey("workspaces.Workspace", on_delete=PROTECT)` | No | Tenant scope |
| `label` | `CharField(max_length=80)` | No | NFC-normalized display name |
| `url` | `CharField(max_length=2048)` | No | Validated HTTPS destination URL (no userinfo/fragment) |
| `event_types` | `JSONField` | No | Sorted unique list of allow-listed event type strings (non-empty) |
| `status` | `CharField(max_length=16)` | No | `"active"` or `"disabled"` |
| `created_at` | `DateTimeField` | No | UTC |
| `updated_at` | `DateTimeField` | No | UTC |

Constraints & Indexes:
- `webhook_endpoint_valid_status`: `CheckConstraint(status__in=["active", "disabled"])`
- `webhook_endpoint_workspace_order_idx`: `Index(fields=["workspace", "created_at", "id"])`

## Model 2: `WebhookSigningSecret` (`apps/integrations/models.py`)

| Field | Type | Null | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `UUIDField` (PK) | No | `uuid.uuid4`, `editable=False` |
| `workspace` | `ForeignKey("workspaces.Workspace", on_delete=PROTECT)` | No | Denormalized tenant scope for unique retry index |
| `endpoint` | `ForeignKey(WebhookEndpoint, on_delete=PROTECT, related_name="signing_secrets")` | No | Owning endpoint |
| `actor_account_id` | `UUIDField` | No | Owner account that created/rotated the secret |
| `action` | `CharField(max_length=16)` | No | `"created"` or `"rotated"` |
| `prefix` | `CharField(max_length=16)` | No | Safe non-secret prefix (e.g. `"whsec_<prefix>"`) |
| `encrypted_secret` | `TextField` | No | Fernet ciphertext (base64 token) |
| `key_digest` | `CharField(max_length=64)` | No | SHA-256 hex of raw `Idempotency-Key` |
| `fingerprint` | `CharField(max_length=64)` | No | SHA-256 hex of `METHOD\nROUTE\ncanonical_json` |
| `created_at` | `DateTimeField` | No | UTC |
| `expires_at` | `DateTimeField` | Yes | `NULL` for current primary; `now + 24h` when rotated out (grace window) |
| `revoked_at` | `DateTimeField` | Yes | Explicit emergency revocation timestamp |

Constraints & Indexes:
- `webhook_secret_valid_action`: `CheckConstraint(action__in=["created", "rotated"])`
- `webhook_secret_one_primary`: `UniqueConstraint(fields=["endpoint"], condition=Q(expires_at__isnull=True, revoked_at__isnull=True))`
- `webhook_secret_retry_unique`: `UniqueConstraint(fields=["workspace", "actor_account_id", "action", "key_digest"])`
- `webhook_secret_valid_expiry`: `CheckConstraint(expires_at__isnull=True | expires_at__gt=F("created_at"))`
- `webhook_secret_valid_revocation`: `CheckConstraint(revoked_at__isnull=True | revoked_at__gte=F("created_at"))`
- `webhook_secret_active_idx`: `Index(fields=["endpoint", "expires_at", "revoked_at"])`
