# Acceptance Quickstart for P1.05 Workspace Settings

Run after implementation against invocation-owned local resources with synthetic accounts. Keep tokens, cookies, reviewer credentials and response bodies out of evidence logs.

## Backend

From the repository root:

```sh
bash scripts/verify-backend.sh
```

The command runs migration drift and upgrade checks, the isolated PostgreSQL and Redis workspace suite and the staging contract tests. Verify:

- A previously created workspace reads its original defaults. A valid partial update persists only supplied changes and returns the committed version. A P1.04 retry returns its stored response, while a new read shows the edited values. Covers SC-001 and SC-005.
- Missing, expired, revoked and ineligible sessions, mismatched workspace IDs and member-only, inactive and absent ownership all produce the documented failures and zero changes. Include Origin, CSRF and scoped response metadata checks. Covers SC-002.
- Invalid body fields, no-op, stale preconditions and injected recorder failure add no event. A real change records one scoped event. Redis exhaustion and outage leave writes closed and reads working. Covers SC-003.
- Concurrent `TransactionTestCase` requests with two real connections, synchronized at the transaction boundary, consume one version once. Verify both write-first and revoke-first ordering, lock timeout behavior and no duplicate event. Covers SC-003 and SC-004.

## Browser fixtures

From `frontend/`:

```sh
npm ci
npx playwright install chromium
npm run format:check
npm run lint
npm run typecheck
npm run build
npm run test:e2e
```

Cover discovery, both languages at 320 and 1280 CSS pixels, keyboard interactions, partial saves, localized errors, cooldown, stale review with explicit resubmission, and uncertain-response recovery. Verify that access loss and an account switch conceal private state and an old response cannot restore it. Covers SC-001 through SC-005.

## Live browser and reviewer proxy

From the repository root:

```sh
python3 scripts/verify-registration-local.py --workspace
python3 scripts/verify-staging-local.py
pre-commit run --all-files
```

1. Walk through sign-in and P1.04 provisioning. Open settings, inspect the initial defaults, and update the workspace in each interface language using separate synthetic accounts. Reload and verify the edited values and interface language independently.
2. Open two tabs on the same settings. Save in the first and confirm the second needs review. Repeat using an intercepted PATCH response only after Django commits to verify the uncertain save confirmation. Inspect event counts through Django in the owned project.
3. Revoke the session and confirm that private settings are hidden. Confirm a different signed-in account cannot access the first account's settings. Revisit the old workspace under its authorized owner and verify its committed settings and unchanged P1.04 replay.
4. Check reviewer authentication is still required through Nginx. With reviewer authentication, verify the scoped GET reaches Django's 401 problem and PATCH without CSRF reaches Django's 403 problem. Both Django responses include no-store and a request ID.

Record the command, environment, revision and SC-001 through SC-005 results in [project status](../../docs/project-status.md). The above is local evidence. Hosted CI and authorized staging follow their existing delivery gates.
