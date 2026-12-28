# P9.01 Acceptance Walkthrough

Use disposable PostgreSQL and Redis, fixture accounts, and synthetic contact information throughout. Follow the repository's [development guide](../../docs/development.md) to install the pinned dependencies and start the local runtime. Use the local verifier so browser and API evidence comes from the same build.

## Story gates

1. Enable CRM in a disposable workspace with `python manage.py grant_crm <workspace-uuid>` inside the local web service. Use an owner session and an integration credential with both CRM scopes. Capture one English inquiry through the dashboard and one Arabic inquiry through the API. Repeat the same submitted create requests with their original idempotency keys and compare 201 receipts. Open the details and verify one lead, audit record, and outbox event per create. Verify that an existing customer matching the input contact still has its original values. **SC-001, SC-005.**
2. In a fixture with two workspaces, two departments and enough leads to paginate, use a read-only provider and a scoped receptionist. Browse and filter, verify hidden detail 404, attempt foreign assignment, and revoke caller access while a write is queued. As the owner, open the same lead twice, submit different corrections against the original ETag, exercise the stale view, then reload. **SC-002, SC-003.**
3. In Playwright, capture, browse and filter, open, edit, assign, and clear an assignment through the real backend. Exercise 320 and 1280 CSS pixel viewports across Arabic and English. Verify page direction, keyboard interactions, focus recovery, validation, and no horizontal overflow. Confirm an unauthorized control is absent, while the server independently rejects the write. **SC-002, SC-004.**
4. Assert outbox and private audit for successful create and edit. Force a transactional failure after an event or audit write and verify rollback across lead, outbox, audit, and retry receipt. Confirm no payload or receipt exposes contact details, notes, or staff email. **SC-005.**

## Repeatable verification

- Backend on isolated Compose: `bash scripts/verify-backend.sh`. This includes the CRM Django and concurrency tests, migration drift, OpenAPI, Nginx contract, and Ruff gates.
- Dev checks in repository root: `ruff check .` and `ruff format --check .`.
- Browser stub coverage and frontend gates: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e`.
- Real browser/staging gate: `python3 scripts/verify-staging-local.py` from root. Its synthetic fixture grants CRM, creates scoped operator accounts, and launches `workspace-leads-live.spec.ts` through the private same-origin shell.
- If the Compose engine is unavailable, explicitly provide isolated local PostgreSQL and Redis settings to `python manage.py test apps.crm.tests apps.workspaces.tests apps.integrations.tests --noinput` and `python manage.py makemigrations --check --dry-run`. Separately run `python -m pytest tests/test_openapi_contract.py tests/test_staging_contract.py`. Run Chromium against a same-origin local reverse proxy to verify the same live flows. Record the exact environment and any gate that could not be run. A stub browser pass alone does not satisfy SC-004.
