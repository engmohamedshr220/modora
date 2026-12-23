# Acceptance Quickstart for P1.06

Run these checks after implementation with synthetic accounts and the repository's disposable local services.

## Backend acceptance

From the repository root:

```sh
python3 -m unittest apps.workspaces.tests.test_permissions_policy
bash scripts/verify-backend.sh
```

- **SC-001**. Provision an owned workspace and add the owner as a non-owner member elsewhere. Verify owned discovery, the settings GET, and a changed PATCH with one settings event attributed to that workspace's owner membership. Verify a non-owner with no owned workspace gets the creation result. Replay the original provisioning request and compare it with the original body after the settings edit.
- **SC-002**. Use well-formed GET and PATCH requests across absent, unrelated, non-owner, inactive, unknown-role/status, missing membership, owner mismatch, and wrong-workspace membership cases. Compare status, problem code, localized text, and shape against a random workspace ID. Check for zero settings disclosures, ETags and writes. Verify missing, expired, revoked and ineligible sessions return the current authentication outcome. Keep the P1.05 transport checks in the same test run.
- **SC-003**. Use two PostgreSQL connections and explicit synchronization. For the membership-first case, hold the save after admission begins and commit the membership deactivation before releasing the save. Verify the locked check rejects it and preserves the settings and event count. For the save-first case, pause after the recorder inserts and before commit. In a separate transaction assert a nonblocking lock attempt on the membership fails with PostgreSQL code `55P03`. Release the save, commit the membership deactivation, then verify a fresh read and save fail while the winning edit has exactly one event. Use finite waits and close worker connections.
- Check a successful discovery and settings GET each issue one Workspaces query after session resolution. Retain the existing migration drift, rate limit, stale ETag, rollback, session revocation and ownership regressions.

## Browser acceptance

From `frontend/`:

```sh
npm ci
npx playwright install chromium
npm run build
npm run test:e2e -- workspace-settings.spec.ts
```

For **SC-004**, exercise the existing read and save tests in both directions and add a same-session loss of membership case in Arabic and English. Hold a successful save response, return a hidden-workspace response during focus revalidation, then release the old response. The current account stays signed in. The form, draft and private data stay absent, and the localized workspace access error remains visible.

From the repository root:

```sh
python3 scripts/verify-registration-local.py --workspace
pre-commit run --all-files
```

The live browser command proves owner entry points, session handling, settings and event compatibility against the local stack. Membership concurrency is tested by the PostgreSQL suite. Record the revision, environment, commands and results for SC-001 through SC-004 in [project status](../../docs/project-status.md#p1--identity-and-tenancy).
