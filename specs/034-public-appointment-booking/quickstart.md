# Verify public appointment booking

Publish an entitled profile with an active public provider assignment. Set the Customer identity policy and enable public appointments. Choose a public slot in English as a guest, save its receipt and check that it creates no Customer. In Arabic, sign in with a separate verified account and complete a manual-approval booking. Check the cutoff-independent approval deadline, CRM outcome, private API detail and removal from available times. Repeat a lost response with the same key and exercise simultaneous public and private requests. Run backend and local private staging gates with synthetic data and the frontend lint, format, type and Chromium checks.

```bash
bash scripts/verify-backend.sh
python3 scripts/verify-staging-local.py
cd frontend
npm run lint && npm run format:check && npm run typecheck && npm run build && npm run test:e2e
```
