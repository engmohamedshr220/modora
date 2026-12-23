# Acceptance Quickstart — P2.01

Run after implementation from the repository root. Use synthetic credentials in the disposable local services and keep generated strings out of command lines, reports and permanent test artifacts.

```sh
bash scripts/verify-backend.sh
python3 scripts/verify-staging-local.py
pre-commit run --all-files
gitleaks detect --no-git --source . --redact
uv export --locked --all-groups --no-hashes --format requirements-txt --output-file /tmp/modora-p201-requirements.txt
uv run pip-audit --no-deps --disable-pip -r /tmp/modora-p201-requirements.txt
```

The backend harness must include `apps.integrations.tests`. On untracked implementation files, run the pre-commit file hooks on the changed Python, shell and Docker paths explicitly. Run frontend checks with installed locked dependencies.

```sh
cd frontend
npm ci
npm exec playwright install chromium
npm run format:check
npm run lint
npm run typecheck
npm run build
npm run test:e2e
```

| Criterion | Required evidence |
| --- | --- |
| SC-001 | Exercise English and Arabic dashboard issue, pagination, rotate and revoke. Check confirmation, one-time display, in-memory copy, metadata-only retry, cleanup on hide/unmount/current authority changes, and a delayed response after authority changes. |
| SC-002 | Test two owned workspaces, wrong owner or inactive membership, cookie versus bearer separation, wrong scope, invalid and cross-workspace cursors, and exact scope membership. Confirm bearer self-scope is derived from the credential in live local API tests. |
| SC-003 | Use independent PostgreSQL connections with bounded synchronization for same-key issue and rotation, competing rotation and revoke, and current authority revalidation. Inject failure after changing the old credential and before recording history. Assert the original remains valid when appropriate, no partial result survives, a retry completes once, expiry boundary is exact, and no request begun after commit can authenticate a revoked credential. |
| SC-004 | Verify real Redis admission across two service instances, separate revoke budget, source limits before lookup, denial on Redis outage, and safe Retry-After. Inspect captured application logs, browser storage, JSON bodies and database metadata for generated fixture secrets. Validate reviewer Basic auth remains required on management, the reviewer header does not reach Django, and self-inspection is closed through that proxy. |
| SC-005 | Upgrade a seeded database from `integrations.0001_initial` with workspace, membership and event fixtures. Confirm historical values and zero default credentials/history and run existing identity, workspace and event regressions. |

Record the working revision, local environment, exact commands and each outcome in [project status](../../docs/project-status.md#p2--developer-access-and-event-delivery). Do not use by-value bearer strings in the evidence. Do not deploy to verify this feature.
