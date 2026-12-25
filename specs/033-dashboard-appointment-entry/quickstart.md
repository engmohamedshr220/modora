# Local verification

In an entitled staging workspace, select an active assigned service, date and time. Choose an existing customer and save. Verify the matching API detail and check that the time is absent from the refreshed slots. Race the real dashboard form against an independent API request for another slot. Verify one 201 and one 409, then read the winning appointment.

```bash
bash scripts/verify-backend.sh
python3 scripts/verify-staging-local.py
cd frontend
npm run lint && npm run format:check && npm run typecheck && npm run build && npm run test:e2e
```

The backend gate passed 295 PostgreSQL tests, 14 OpenAPI tests and 15 staging contract tests. The preview suite passed 105 Chromium tests. Live staging ran the four staging-only schedule cases, including the form/API race, API detail reconciliation, and slot refresh. The independent defensive review verified the fix for concealed workspace access loss.
