# Research — Versioned OpenAPI, Error & Pagination Contracts

**Feature** P2.02 · **Branch** `014-openapi-contracts` · **Date** 2026-12-23 · [Specification](spec.md)

## Codebase Findings (Inspected 2026-12-23)

### 1. Registered `/v1/` Routes

From `modora/urls.py`:
- `healthz` → `modora.health.health` (outside `/v1/`, excluded from `/v1/openapi.json`)
- `v1/` → `apps.workspaces.api.urls`:
  - `GET, PATCH /v1/workspaces/current` (`current_workspace_endpoint`)
  - `POST /v1/workspaces` (`workspace_endpoint`, `operation="create"`)
  - `GET /v1/workspaces/owned` (`workspace_endpoint`, `operation="owned"`)
- `v1/` → `apps.integrations.api.urls`:
  - `GET, POST /v1/api_credentials` (`management_endpoint`, `operation="collection"`)
  - `GET /v1/api_credentials/self` (`self_endpoint`)
  - `POST /v1/api_credentials/<str:identifier>/rotate` (`management_endpoint`, `operation="rotate"`)
  - `POST /v1/api_credentials/<str:identifier>/revoke` (`management_endpoint`, `operation="revoke"`)
- `v1/identity/` → `apps.identity.api.urls`:
  - `POST /v1/identity/recovery/request`
  - `POST /v1/identity/recovery/resend`
  - `POST /v1/identity/recovery/complete`
  - `GET /v1/identity/sessions/csrf`
  - `POST /v1/identity/sessions`
  - `POST /v1/identity/sessions/current/revoke`
  - `POST /v1/identity/sessions/revoke-all`
  - `POST /v1/identity/sessions/current/activity`
  - `GET /v1/identity/sessions/current`
  - `POST /v1/identity/registrations/request`
  - `POST /v1/identity/registrations/resend`
  - `POST /v1/identity/registrations/complete`
- New in P2.02:
  - `GET /v1/openapi.json`

Total: **20 unique paths, 22 HTTP operations**.

### 2. Current Inconsistencies Found

| Area | `apps/identity/api/views.py` (registrations) | `apps/identity/api/session_transport.py` (sessions/recovery) | `apps/workspaces/api/transport.py` (workspaces) | `apps/integrations/api/transport.py` (api_credentials) | Target (`docs/contract-conventions.md` §5–§7) |
| --- | --- | --- | --- | --- | --- |
| `Modora-Request-Id` | Generates new `uuid4()` inside view; **ignores** client header! | Middleware echoes valid UUID or generates `uuid4()` | Covered by `SessionResponseMiddleware` | Covered by `SessionResponseMiddleware` | Echo valid canonical UUID or generate `uuid4()` on **all** `/v1/*` paths |
| Problem `type` | `/problems/<code>` | `/problems/<code>` | `/errors/<code>` | `/problems/<code>` | `/errors/<code>` |
| Problem `errors` key | Omitted unless `field` is set; items lack `message` | Always omitted | Always present (`[]` when empty); items have `{field, code, message}` | Omitted unless `field` is set; items have `{field, code, message}` | Always present (`[]` when empty); items have `{field, code, message}` |
| `locale_for` | Uses `apps.identity.api.transport.locale_for` | Uses `apps.identity.api.transport.locale_for` | Uses `apps.identity.api.transport.locale_for` | Uses `apps.identity.api.transport.locale_for` | Shared helper in `modora/api/transport.py` (re-exported for compat) |
| Pagination | N/A | N/A | N/A | `pagination()` + `page_link()` in `apps/integrations/api/credentials.py`; `CredentialCursors` in `infrastructure/credentials.py` | Shared helpers in `modora/api/pagination.py`; `api_credentials` retains salt `modora.api_credentials.cursor.v1` |
| `Vary` header | Missing `Accept-Language` | `Cookie, Accept-Language` (+ `Modora-Workspace` on scoped routes, `Authorization, Accept-Language` on `/self`) | Same | Same | Preserve existing `Vary` rules; add `Accept-Language` on `/v1/identity/registrations/*` and `/v1/openapi.json` (if error localization varies) |

### 3. Existing Dependencies (`pyproject.toml`)

Runtime dependencies are strictly:
- `Django~=5.2.0`
- `djangorestframework>=3.18.2,<3.19`
- `psycopg[binary]~=3.2`
- `celery[redis]~=5.5`
- `redis~=5.2`
- `cryptography>=50,<51`

There is **no** `drf-spectacular`, `pyyaml`, or `jsonschema`. Because Modora's `/v1/` endpoints are lightweight Django function views (not DRF `APIView`/ViewSets with inferred serializers), adding `drf-spectacular` would pull extra transitive dependencies and still require manual schema annotations.

## Architecture Decisions

### Decision 1 — Shared HTTP contract helpers in `modora/api/` (no new Django app)
- **Choice:** Create a minimal pure-HTTP package `modora/api/` containing:
  - `transport.py`: `resolve_request_id()`, `locale_for()`, `problem_response()`, `ModoraRequestIdMiddleware` (for all `/v1/` paths)
  - `pagination.py`: `parse_pagination()`, `build_page_link()`, `page_envelope()`, `SignedCursorCodec`
  - `openapi.py`: deterministic pure-Python OpenAPI `3.1.0` document builder
  - `views.py`: `openapi_document()` handler for `GET /v1/openapi.json`
- **Rationale:** Zero migrations, zero new installed apps, zero cross-domain coupling (domain apps import shared HTTP contract helpers from `modora.api`, never from each other). Keeps `apps/<domain>/api/` layers thin and free of domain/ORM/infra imports.

### Decision 2 — Standardize Problem Details on `docs/contract-conventions.md` Part A §7
- **Choice:** Unify all `/v1/` errors on `type: "/errors/<code>"` with all 7 fields always present (`type`, `title`, `status`, `code`, `detail`, `request_id`, `errors[]`). Each `errors[]` item always has `field`, `code`, and localized `message`.
- **Compatibility note:** Existing tests in `apps/identity/tests/`, `apps/workspaces/tests/`, or `apps/integrations/tests/` that explicitly assert `"/problems/"` or omit `"errors"` will be updated in the same implementation pass to assert the canonical contract. Status codes, `code` values, `Retry-After`, `Allow`, and `WWW-Authenticate: Bearer` headers remain 100% unchanged.

### Decision 3 — Extend `Modora-Request-Id` middleware to all `/v1/` paths
- **Choice:** Move `request_id()` and `Modora-Request-Id` header injection into `modora/api/transport.py` (either inside a dedicated `RequestIdMiddleware` placed immediately before `SessionResponseMiddleware`, or unified in `SessionResponseMiddleware`).
- **Recommended:** Keep `SessionResponseMiddleware` focused on session/cookie/CSRF/`Cache-Control: no-store`/`Vary` headers for existing browser/credential paths, and put `V1ContractMiddleware` in `modora/api/transport.py` to handle `request.modora_request_id` and `response["Modora-Request-Id"]` for **every** path starting with `/v1/`. That minimizes blast radius on P1.02–P2.01 `Vary` and `Cache-Control` behavior.
- **Note on `apps/identity/api/views.py`:** Replace `request_id = str(uuid.uuid4())` with `request.modora_request_id` and remove redundant header overwrites so client-supplied valid UUIDs are echoed on `/v1/identity/registrations/*`.

### Decision 4 — Deterministic OpenAPI 3.1.0 builder + URL resolver drift test
- **Choice:** Build the OpenAPI `3.1.0` document as a pure Python `dict` in `modora/api/openapi.py` and serve it via `JsonResponse` (`application/json`). Enforce exact drift checking in `tests/test_openapi_contract.py` by recursively traversing `django.urls.get_resolver().url_patterns` for all patterns under `v1/`.
- **Why not `application/vnd.oai.openapi+json`?** `docs/contract-conventions.md` Part A §5 specifies `application/json` for responses, and browsers/Vite/`fetch`/Playwright handle `application/json` seamlessly.
- **Why no caching layer / DB storage?** The document is static in-memory data (~25 KB); returning a freshly serialized `JsonResponse` (or module-level frozen JSON bytes) is sub-millisecond, stateless, and requires no DB or Redis.

### Decision 5 — Pagination reuse without breaking P2.01 cursors
- **Choice:** `modora/api/pagination.py` implements `parse_pagination(request, default=25, maximum=100)`, `build_page_link(request, base_path, limit, cursor)`, `page_envelope(results, next_url, previous_url)`, and `SignedCursorCodec(salt)`. `apps/integrations/infrastructure/credentials.py` delegates to `SignedCursorCodec(salt="modora.api_credentials.cursor.v1")` so existing in-flight cursors remain 100% compatible.
