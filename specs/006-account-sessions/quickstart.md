# Acceptance Quickstart — P1.02 Account Sessions

Run after the implementation and harness tasks are complete. Use the current pinned Node and a local Docker engine. Use generated synthetic accounts. Keep passwords, registration codes, CSRF data, cookies, request bodies and contact data out of logs and artifacts. [Implementation tasks](tasks.md)

## Automated checks

From the repository root run `bash scripts/verify-backend.sh`. It allocates its own PostgreSQL and Redis project and verifies migration drift, repeated migration, and the identity tests. Check the session test modules for exact-boundary expiry, credential recheck under contention, scoped revocation, CSRF, shared admission and bounded cleanup. Confirm P1.01 registration still creates no platform session.

From `frontend/` run the existing frontend gates.

```sh
npm ci
npx playwright install chromium
npm run format:check
npm run lint
npm run typecheck
npm run build
npm run test:e2e
```

From the repository root run `pre-commit run --all-files`. Record each result. The frontend CI suite controls browser/API responses with fixtures. Use the live walkthrough for actual cookies, persistence and proxies.

## Live local browser checks

Run `python3 scripts/verify-registration-local.py --sessions` with the pinned Node on PATH. The harness uses an owned disposable Compose project, Vite and Mailpit, verifies the zero-session registration baseline first and then reuses the resulting synthetic accounts. The regular command without `--sessions` still runs registration acceptance.

1. Register and then sign in through the real browser in English and Arabic at 320 and 1280 CSS pixels. Navigate with the keyboard, check direction and private account data, and reload. Confirm that registration set neither the Django nor the platform session cookie. Confirm session cookies are HttpOnly and host-only and have SameSite=Lax. Use enforced HTTPS backend contract tests to verify Secure flags.
2. In one active context compare the deadlines before and after reload and after clicking **Stay signed in**. Check that passive reads leave the deadlines unchanged and that the explicit action moves only the idle deadline. Use the backend controlled-clock tests for exact deadline and overrun results.
3. In independent browser contexts sign in to the same account twice and to a different account once. Sign out of one same-account browser and check that its old credential can no longer fetch current status. Sign in to that browser again, then confirm **Sign out everywhere** in the other same-account browser. Both must lose access on their next status check and the different account must retain access. Cancel the confirmation once before doing the real action. Sign out the remaining context to leave zero active sessions.
4. Record successful browser combinations, revision, commands, pass/fail results and cleanup in [the ledger](../../docs/project-status.md). Separate synthetic CI fixture results, live Docker results and hosted acceptance evidence.

## Private staging and delivery

Run `python3 scripts/verify-staging-local.py` as a disposable diagnostic. Expect reviewer authentication on `/sign-in` and the session API, no upstream backend port, and successful CSRF bootstrap through the authenticated loopback proxy. Keep the registration smoke and source sanitization checks. Hosted verification and authorized staging rehearsal still follow [P0.04](../004-ci-isolated-staging/quickstart.md). The loopback HTTP runs don't verify production TLS.
