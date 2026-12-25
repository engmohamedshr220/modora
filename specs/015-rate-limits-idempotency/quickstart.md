# Quickstart — Verify P2.03 Shared Rate Limits & Idempotent Writes

**Feature** P2.03 · **Branch** `015-rate-limits-idempotency`

## 1. Lint & Format

```bash
uv run ruff check .
uv run ruff format --check .
```

## 2. Full Isolated Backend Gate (Real PostgreSQL + Redis)

```bash
bash scripts/verify-backend.sh
```

Expected:
- Additive migration `integrations.0003_idempotency_record` applies cleanly with zero drift.
- `test_rate_limiter.py`, `test_idempotency.py`, `test_idempotency_concurrency.py` all pass alongside existing P1.04, P2.01, and P2.02 suites.
- Zero new dependencies in `pyproject.toml`.
