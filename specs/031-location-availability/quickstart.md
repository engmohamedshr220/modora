# Local verification

Configure an appointment service with a location zone, assign a provider and give it local hours with a break. Use the workspace availability editor to choose the assignment and a future date. Check the response has the same local offset and duration as the displayed slots. Run the backend test suite and the disposable staging browser verifier. Run frontend lint, format, type checks, build and browser regression from `frontend`.

```bash
bash scripts/verify-backend.sh
python3 scripts/verify-staging-local.py
cd frontend
npm run lint && npm run format:check && npm run typecheck && npm run build && npm run test:e2e
```

## Local evidence

On 2026-12-24 the isolated backend gate passed 285 PostgreSQL tests, 14 OpenAPI tests, 15 staging contract tests, lint, migration checks, and runtime probes. Frontend lint, formatting, type checking, build, and 102 browser regression tests passed. Disposable staging ran the three live workflows and verified a future Cairo slot's UTC instants and displayed local offset. Independent defensive review confirmed the tenant and credential checks. Its bounded-query finding was resolved with the database-enforced occupied span and indexed lower bound.
