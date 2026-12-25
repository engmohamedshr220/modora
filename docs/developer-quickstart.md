# Modora Developer Quickstart

This guide walks through discovering Modora's `/v1/` API contract, authenticating with a sandbox API credential, reading/updating workspace settings, handling pagination and errors, and verifying signed webhooks.

## 1. Seed an Isolated Sandbox Workspace

Sandbox seeding is explicitly disabled by default and must never be enabled in production.

```bash
MODORA_SANDBOX_ENABLED=1 python manage.py seed_sandbox --with-sample-event --json
```

Save the printed `token` as `MODORA_TOKEN` (it is shown once and never stored in plaintext).

## 2. Discover the OpenAPI 3.1 Contract

```bash
curl -sS http://127.0.0.1:8000/v1/openapi.json | jq '.openapi, (.paths | keys | length)'
```

Every `/v1/` response echoes a canonical lowercase UUID `Modora-Request-Id` header.

## 3. Inspect Your API Credential

```bash
curl -sS http://127.0.0.1:8000/v1/api_credentials/self \
  -H "Authorization: Bearer ${MODORA_TOKEN}"
```

## 4. Read and Update Workspace Settings

Read current workspace settings (note the `ETag` response header):

```bash
curl -i -sS http://127.0.0.1:8000/v1/workspaces/current \
  -H "Authorization: Bearer ${MODORA_TOKEN}"
```

Update settings with optimistic concurrency (`If-Match`) and safe retries (`Idempotency-Key`):

```bash
curl -i -sS -X PATCH http://127.0.0.1:8000/v1/workspaces/current \
  -H "Authorization: Bearer ${MODORA_TOKEN}" \
  -H "Content-Type: application/json" \
  -H "If-Match: \"<etag-from-get>\"" \
  -H "Idempotency-Key: <uuid>" \
  -d '{"currency": "USD"}'
```

## 5. Cursor Pagination

Collection endpoints (such as `GET /v1/api_credentials`, `GET /v1/webhook_endpoints`, and `GET /v1/webhook_deliveries`) accept `limit` (`1..100`, default `25`) and opaque `cursor`, returning:

```json
{
  "next": "https://api.example.com/v1/webhook_endpoints?limit=25&cursor=<opaque>",
  "previous": null,
  "results": []
}
```

## 6. Bilingual RFC 9457 Problem Details

All `/v1/` errors return `application/problem+json` with `type` (`/errors/<code>`), `title`, `status`, `code`, `detail`, `request_id`, and `errors[]`. Pass `Accept-Language: ar` for Arabic messages or `Accept-Language: en` for English.

## 7. Rate Limits & Idempotency

- Exceeding a rate limit returns `429 rate_limited` with a `Retry-After` header in seconds.
- Replaying a completed write with the same `Idempotency-Key` and payload returns the original response with `Idempotent-Replayed: true`.
- Reusing a key with a different payload returns `409 idempotency_key_reused`.

## 8. Verify Webhook Signatures (`Modora-Signature`)

Modora signs the exact raw UTF-8 request body with HMAC-SHA256 using `Modora-Signature: t=<unix>,v1=<hex>[,v1=<hex>]` (multiple `v1=` values appear during the 24-hour secret rotation overlap window):

```python
import hashlib
import hmac
import time


def verify_modora_signature(raw_body: bytes, header: str, secret: str, max_age: int = 300) -> bool:
    parts = [p.strip() for p in header.split(",") if "=" in p]
    timestamp = None
    signatures = []
    for part in parts:
        key, value = part.split("=", 1)
        if key == "t":
            timestamp = int(value)
        elif key == "v1":
            signatures.append(value)
    if timestamp is None or not signatures or abs(int(time.time()) - timestamp) > max_age:
        return False
    expected = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("ascii") + raw_body,
        hashlib.sha256,
    ).hexdigest()
    return any(hmac.compare_digest(expected, candidate) for candidate in signatures)
```
