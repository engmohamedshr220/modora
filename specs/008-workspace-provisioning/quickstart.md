# Acceptance Quickstart — P1.04 Workspace Provisioning

Run after implementation on owned local resources with synthetic accounts. Keep account credentials, cookies, names, retry keys and body contents out of logs and artifacts. Record counts and stable error codes.

## PostgreSQL, Redis and transport

From the repository root run:

```sh
bash scripts/verify-backend.sh
```

The gate must run migration drift, migrate/upgrade, baseline database checks, existing identity tests and `apps.workspaces.tests`. Use real PostgreSQL `TransactionTestCase` and synchronized separate connections for matching-key overlap, different-key overlap, rollback after event insertion, revocation before the provisioning lock and the inverse ordering, and database uniqueness. Expect this final state per successful account:

| Record | Count | Evidence |
| --- | --- | --- |
| Workspace | 1 | Owner-scoped read returns the unchanged winner on all committed retries. |
| Active owner membership | 1 | Matches the owner and workspace. Membership elsewhere survives. |
| Creation event | 1 | Stable event ID, original request ID and no workspace name or contact data. |
| Winning receipt | 1 | Original response on replay. Same key with changed payload returns 409. |

Use enforced-CSRF clients for missing and stale sessions, cross-account attempts, forged workspace context, wrong origin, malformed/oversized JSON, invalid names, replay response headers and localized errors. Exercise shared Redis with separate clients, confirm positive `Retry-After` and zero writes on denial, and verify that owner lookup still succeeds during a Redis outage. Aligned checks cover SC-002, SC-003 and SC-005.

## Browser fixtures

From `frontend/` run:

```sh
npm ci
npx playwright install chromium
npm run format:check
npm run lint
npm run typecheck
npm run build
npm run test:e2e
```

Exercise both languages at 320 and 1280 CSS pixels, proper focus and direction, account entry, pending state, replay after an uncertain response, language toggle during pending submission, cooldown, reopening after another tab wins, and expired-session recovery. Assert no private rendering before authorization and no submission data in browser storage. Aligned checks cover SC-001, SC-003, SC-004 and SC-005.

## Live browser against an owned stack

After installing the browser dependencies above, from the repository root run:

```sh
python3 scripts/verify-registration-local.py --workspace
pre-commit run --all-files
```

1. Reuse the registration harness to obtain synthetic verified accounts, sign in, and reach Workspace through `/account` in Arabic and English.
2. Create one workspace per exercised account through Vite and Django. In one account discard the delivered browser response after the server commits and retry the same attempt. Verify 201, replay header, same workspace ID, and no duplicate records. On a second account reach the saved workspace after reload. Reusing a header key across accounts must never disclose the first account's result.
3. Revoke one session, revisit the private route, and verify sign-in is required. Sign in again and verify the owner record is unchanged. Check the four committed row counts and the event/receipt scope using Django inside the invocation-owned project.
4. The backend gate checks the staging Nginx configuration. Run `python3 scripts/verify-staging-local.py` against an owned local staging project to confirm both private routes reach Django through the reviewer boundary. Keep hosted P0.04 and authorized staging evidence separate.

Use SC-001 through SC-005 to record evidence in [project status](../../docs/project-status.md). [Task checkpoints](tasks.md)
