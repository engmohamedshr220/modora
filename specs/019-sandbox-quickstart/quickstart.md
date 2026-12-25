# Quickstart — Verify P2.07 Sandbox & Developer Quickstart

**Feature** P2.07 · **Branch** `019-sandbox-quickstart`

```bash
uv run ruff check . && uv run ruff format --check .
gitleaks detect --no-git --source . --redact
bash scripts/verify-backend.sh
```

Expected:
- `seed_sandbox` refuses to run unless `MODORA_SANDBOX_ENABLED=1`.
- `gitleaks` reports zero leaked secrets in `docs/developer-quickstart.md` or scripts.
- All backend tests including `test_seed_sandbox.py` pass with zero new migrations.
