# Contract — Shared Rate Limits & Idempotency

**Feature** P2.03 · **Branch** `015-rate-limits-idempotency`

## 1. Rate Limiting Contract

### Headers & Error Responses
- Allowed request: proceeds normally (no mandatory rate-limit headers in P2.03; additive in future if needed).
- Denied request (any applicable budget exceeded):
  - Status: `429 Too Many Requests`
  - Content-Type: `application/problem+json`
  - Header: `Retry-After: <integer seconds >= 1>`
  - Body: RFC 9457 Problem Details with `type: "/errors/rate_limited"`, `code: "rate_limited"`, `status: 429`, `request_id`, `errors: []`, localized AR/EN.
- Redis outage / error:
  - Status: `503 Service Unavailable`
  - Content-Type: `application/problem+json`
  - Body: `type: "/errors/service_unavailable"`, `code: "service_unavailable"`, `status: 503`, `request_id`, `errors: []`.
  - **Fail-closed:** zero DB writes executed.

### Configured Baseline Budgets (`modora/settings.py`)

| Flow | Budget key | Limit / Window |
| --- | --- | --- |
| Identity registration send | `send_operation_source` / `send_operation_address` / `send_source` / `send_address` / `cooldown` / `send_global` | 12/h, 3/h, 20/h, 5/h, 1/60s, 60/60s |
| Identity registration complete | `complete_source` / `complete_address` / `complete_global` | 40/15m, 10/15m, 60/60s |
| Identity sign-in | `source` / `address` / `global` | 20/15m, 8/15m, 60/60s |
| Identity recovery send | `send_source` / `send_address` / `cooldown` / `send_global` | 12/h, 4/h, 1/60s, 45/60s |
| Identity recovery complete | `complete_source` / `complete_address` / `complete_global` | 20/15m, 5/15m, 40/60s |
| Workspace provisioning | `account` / `source` | 10/60s, 60/60s |
| Workspace settings | `account_workspace` / `source` | 30/60s, 120/60s |
| API credentials list | `account_workspace` / `source` | 60/60s, 120/60s |
| API credentials mutate (issue/rotate) | `account_workspace` / `source` | 10/60s, 30/60s |
| API credentials revoke | `account_workspace` / `source` | 30/60s, 60/60s |
| API credentials bearer self | `source` (pre-lookup) / `credential` / `workspace` | 120/60s, 60/60s, 300/60s |

## 2. Idempotency Contract

### Request Header
- `Idempotency-Key: <string>`
- Validation: printable ASCII excluding whitespace, length `1..255` (`^[!-~]{1,255}$`).
- Invalid/missing on required endpoint → `400 validation_error` (`errors: [{ "field": "idempotency_key", "code": "invalid", "message": "..." }]`).

### Scope & Fingerprint
- Scope key: `(workspace_id, caller_type, caller_id, operation, sha256(raw_key))`
- Fingerprint: `sha256(f"{method.upper()}\n{route}\n{canonical_json}")`
  where `canonical_json = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))`.

### Behavior Matrix

| Existing row state | Fingerprint match? | Response | Side effects |
| --- | --- | --- | --- |
| None | — | Execute mutation; return its status & JSON body (no `Idempotent-Replayed` header) | Mutation + `IdempotencyRecord(completed)` commit together |
| `completed` | Yes | Return stored `response_status` & `response_body` + `Idempotent-Replayed: true` | None |
| `in_progress` | Yes | `409 idempotency_in_progress` + `Retry-After: 1` | None |
| `in_progress` or `completed` | No | `409 idempotency_key_reused` | None |

### Retention & Cleanup
- `IDEMPOTENCY_RETENTION_HOURS = 24` (configurable in `modora/settings.py`, minimum enforced `>= 24`).
- Cleanup task `integrations.purge_expired_idempotency_records` runs hourly via Celery Beat (`BATCH_SIZE = 500`, `MAX_BATCHES = 10`).

### Exceptions Preserved
- **P1.04 (`POST /v1/workspaces`):** Platform-scoped before workspace exists (`ProvisioningReceipt`).
- **P2.01 (`POST /v1/api_credentials`, `/rotate`):** Metadata-only replay (`CredentialLifecycleEntry`) so plaintext secrets are never stored or redisclosed.
