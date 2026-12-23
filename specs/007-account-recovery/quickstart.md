# Acceptance Quickstart — P1.03 Recover Account Access

Run after the implementation and harness tasks are complete. Use the pinned Node version, a local Docker engine and synthetic accounts. Report counts and outcomes. Keep credentials, codes, cookies and request bodies out of output and artifacts. [Implementation tasks](tasks.md)

## Backend and browser gates

From the repository root run:

```sh
bash scripts/verify-backend.sh
```

Expect the existing isolated PostgreSQL/Redis gate to pass migration drift, repeated migration and `apps.identity.tests`. Run the recovery cases on real PostgreSQL with `TransactionTestCase`, independent connections and deterministic barriers. Exercise exact expiry and resend boundaries, replay, rollback, all account-state acknowledgements, shared Redis limits, delayed mail, and two lock orderings for reset versus old-password sign-in. Preserve the P1.01 registration and P1.02 session suites.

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

The fixtures cover Arabic and English, desktop and mobile, keyboard flow and focus, code replacement, address correction, language switching, pending and retry states, and redaction. Then run `pre-commit run --all-files` from the repository root.

## Live recovery through Mailpit

From the repository root run `python3 scripts/verify-registration-local.py --recovery`. The existing owned registration stack supplies PostgreSQL, Redis, the worker and Beat, Vite and Mailpit. The overlay configures `support@modora.test` as a local synthetic reply address. Use the same verified registration accounts and preserve the existing account and session count checks. Allow up to 90 seconds per mail poll and 420 seconds for the recovery-enabled Node walkthrough.

1. From sign-in use the keyboard to reach recovery in Arabic and English at 320 and 1280 CSS pixels. Request a code, retrieve the recovery email from Mailpit by recipient and message type, enter the current code and matching new password, and verify localized confirmation. Wait for the reset notice, verify its locale and `Reply-To`, then sign in with the distinct new password. Check the old password is rejected and the two emails contain only their intended information.
2. In one combination, request a replacement after the server's cooldown. Verify the previous code is rejected and the newer code completes the flow. Exercise mistyped-address correction and retry-state copy in Playwright fixtures and cover the exact cooldown, expiry and interrupted mail cases with controlled backend checks.
3. Before resetting one registration account, sign it in on two independent browser contexts. Sign a second account in on a third. Verify a recovery request preserves all three sessions, then reset from a fourth signed-out context. Both original sessions for the reset account lose access on their next authority checks and the other account stays signed in. Verify the reset browser gets zero session cookies or authority until normal sign-in. Sign out the remaining sessions before the harness's final count check.

Run `python3 scripts/verify-registration-local.py --sessions` to retain the existing live session regression evidence. Run `python3 scripts/verify-staging-local.py` to check reviewer authentication for `/recover-account` and the recovery API, successful authenticated page/CSRF bootstrap, rejection of a recovery POST missing CSRF, and that the owned staging stack publishes no backend port. Hosted P0.04 acceptance and an authorized staging rehearsal follow the [existing staging quickstart](../004-ci-isolated-staging/quickstart.md).

## Evidence by outcome

| Outcome | Record in the [project ledger](../../docs/project-status.md) |
| --- | --- |
| SC-001 | Four live browser combinations, matching localized code and notice, and new/old credential outcomes |
| SC-002 | Boundary and fault checks, invalid-code rejection and successful replacement or correction |
| SC-003 | PostgreSQL races and rollback, three pre-existing sessions in the live flow, notice count and unrelated-account access |
| SC-004 | Two independent Redis clients, all four account states in both languages, controlled timing comparison and independent mail delivery |
| SC-005 | Origin/CSRF guard, identity audience, secret redaction, unchanged scoped records and private staging diagnostic |

Record date, revision, commands, environment, results and cleanup. Keep local acceptance and hosted delivery evidence distinct.
