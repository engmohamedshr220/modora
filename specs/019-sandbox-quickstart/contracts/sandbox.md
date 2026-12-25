# Contract — Sandbox CLI & Developer Quickstart Verification

**Feature** P2.07 · **Branch** `019-sandbox-quickstart`

## `python manage.py seed_sandbox`

| Option | Default | Behavior |
| --- | --- | --- |
| `--slug` | random 8-char hex | Suffix for `sandbox-<slug>@example.invalid` |
| `--locale` | `en` | Initial workspace locale (`en` or `ar`) |
| `--with-sample-event` | `false` | Records one sample `workspace.updated` event |
| `--json` | `false` | Emits machine-readable JSON to stdout |

**Guard:** Exits non-zero (`CommandError`) unless `MODORA_SANDBOX_ENABLED == "1"`.

## `docs/developer-quickstart.md` Required Sections

1. Prerequisites & sandbox seeding (`seed_sandbox`)
2. Discover the versioned API (`GET /v1/openapi.json`)
3. Authenticate & self-inspect (`GET /v1/api_credentials/self`)
4. Read & update workspace settings (`GET`/`PATCH /v1/workspaces/current` with `ETag`/`If-Match` & `Idempotency-Key`)
5. Cursor pagination (`limit`, `cursor`, `{next, previous, results}`)
6. Errors (`application/problem+json`, `Modora-Request-Id`, `Accept-Language: ar|en`) & rate limits (`429` + `Retry-After`)
7. Webhook subscriptions, delivery inspection & replay
8. Constant-time HMAC-SHA256 `Modora-Signature` verification (Python 3.12 stdlib snippet)
