# Data Model — Shared Rate Limits & Idempotent Writes

**Feature** P2.03 · **Branch** `015-rate-limits-idempotency` · **Date** 2026-12-23 · [Specification](spec.md)

## New Model: `IdempotencyRecord` (`apps/integrations/models.py`)

Migration: `apps/integrations/migrations/0003_idempotency_record.py` (additive, starts empty).

| Field | Type | Null | Default / Rule |
| --- | --- | --- | --- |
| `id` | `UUIDField` (PK) | No | `uuid.uuid4`, `editable=False` |
| `workspace` | `ForeignKey("workspaces.Workspace", on_delete=PROTECT)` | No | Tenant scope |
| `caller_type` | `CharField(max_length=32)` | No | `"member"` or `"api_credential"` |
| `caller_id` | `UUIDField` | No | Account ID (`member`) or credential ID (`api_credential`) |
| `operation` | `CharField(max_length=100)` | No | Stable operation name (e.g. `"webhooks.create"`) |
| `key_digest` | `CharField(max_length=64)` | No | SHA-256 hex digest of raw `Idempotency-Key` |
| `fingerprint` | `CharField(max_length=64)` | No | SHA-256 hex digest of `METHOD\nROUTE\ncanonical_json` |
| `status` | `CharField(max_length=16)` | No | `"in_progress"` or `"completed"` |
| `response_status` | `PositiveSmallIntegerField` | Yes | HTTP status (100–599) when `completed`; `NULL` when `in_progress` |
| `response_body` | `JSONField` | Yes | Exact JSON response body when `completed`; `NULL` when `in_progress` |
| `created_at` | `DateTimeField` | No | UTC creation instant |
| `completed_at` | `DateTimeField` | Yes | UTC completion instant when `completed`; `NULL` when `in_progress` |
| `expires_at` | `DateTimeField` | No | Retention deadline (`>= created_at + 24h`) |

### Constraints

1. `idempotency_record_scope_unique`: `UniqueConstraint(fields=["workspace", "caller_type", "caller_id", "operation", "key_digest"])`
2. `idempotency_record_valid_caller`: `CheckConstraint(caller_type__in=["member", "api_credential"])`
3. `idempotency_record_valid_status`: `CheckConstraint(status__in=["in_progress", "completed"])`
4. `idempotency_record_valid_shape`:
   - `status="in_progress"` requires `response_status IS NULL`, `response_body IS NULL`, `completed_at IS NULL`
   - `status="completed"` requires `response_status IS NOT NULL` (`100 <= response_status <= 599`), `response_body IS NOT NULL`, `completed_at IS NOT NULL`
5. `idempotency_record_valid_expiry`: `CheckConstraint(expires_at__gt=F("created_at"))`

### Indexes

- `idempotency_record_expiry_idx`: `(expires_at, id)` for bounded batched purge queries.

### Existing Models (Unchanged)

- `apps.workspaces.models.ProvisioningReceipt` — platform-scoped P1.04 receipt (before workspace exists).
- `apps.integrations.models.CredentialLifecycleEntry` — workspace-scoped P2.01 metadata-only replay (one-time secret safety).

## Redis Key Format (No New Database Table)

```text
<namespace>:<scope>:<salted_hmac_sha256_hex>
```

| Scope | Identifier hashed | Example namespace |
| --- | --- | --- |
| `source` | Client IP string | `modora:identity:*`, `modora:workspaces:*`, `modora:integrations:*` |
| `account` / `user` | Account UUID | `modora:workspaces:provision:v1` |
| `account_workspace` | `<account_uuid>:<workspace_uuid>` | `modora:workspaces:settings:v1`, `modora:integrations:credentials:v1` |
| `credential` | API credential UUID | `modora:integrations:credentials:v1` |
| `workspace` | Workspace UUID | `modora:integrations:credentials:v1` |
| `global` | Literal `"all"` | `modora:identity:*` |

Value: integer request count within the fixed window; TTL set on first accepted request (`INCR` → `if count == 1 then EXPIRE`).
