# Quickstart — Verify P2.02 OpenAPI, Error & Pagination Contracts

**Feature** P2.02 · **Branch** `014-openapi-contracts`

## 1. Lint & Format

```bash
uv run ruff check .
uv run ruff format --check .
```

## 2. Run OpenAPI Contract & Drift Tests

```bash
uv run python -m pytest -p no:cacheprovider tests/test_openapi_contract.py
```

## 3. Run Full Isolated Backend Gate

```bash
bash scripts/verify-backend.sh
```

Expected:
- Zero new migrations (`makemigrations --check --dry-run` passes).
- Zero new dependencies in `pyproject.toml`.
- `tests/test_openapi_contract.py` passes alongside `tests.test_database_baseline`, `tests.test_migration_upgrade`, `apps.identity.tests`, `apps.workspaces.tests`, and `apps.integrations.tests`.

## 4. Spot-Check `GET /v1/openapi.json` Manually (when server is running)

```bash
# Echoes valid lowercase UUID
curl -i -H "Modora-Request-Id: 11111111-1111-4111-8111-111111111111" \
  http://127.0.0.1:8000/v1/openapi.json | head -n 20

# Arabic localized Problem Details on invalid query param
curl -i -H "Accept-Language: ar" \
  "http://127.0.0.1:8000/v1/openapi.json?foo=bar"
```

Expected error body: `Content-Type: application/problem+json`, `type: "/errors/validation_error"`, Arabic `title`/`detail`, matching `request_id`, and `errors: [{"field": "query", "code": "invalid", "message": "..."}]`.
