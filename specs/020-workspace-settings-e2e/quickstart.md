# Quickstart — Verify P2.08 Workspace Settings E2E (P2 Exit Check)

**Feature** P2.08 · **Branch** `020-workspace-settings-e2e`

```bash
uv run ruff check . && uv run ruff format --check .
gitleaks detect --no-git --source . --redact
bash scripts/verify-backend.sh
cd frontend && npm run typecheck && npm run build && npm run test:e2e
```

P2 Exit Check passes when all 6 items in [spec.md](spec.md#success-criteria-p2-exit-check) succeed with zero new migrations and zero new dependencies.
