# Local verification

In an entitled workspace, open appointment policy, set the workspace buffers, enable approval-based public booking with a configurable deadline and cutoff, and reload. Set and then clear an active appointment service's override. Compare the resolved buffers. Verify an external credential reads the same settings and that a stale write returns 412.

Run `bash scripts/verify-backend.sh` and `python3 scripts/verify-staging-local.py`. From `frontend` run `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run build`, and `npm run test:e2e`.

## Local evidence

The 2026-12-24 isolated backend gate passed 272 PostgreSQL tests, 14 OpenAPI tests and 15 staging contract tests, including foreign service rejection, first-write concurrency, transactional rollback, and old and new credential scopes. Frontend lint, formatting, type checking, build and 100 Chromium regression tests passed. The staging-only cases passed separately and verified policy saves and reloads, service buffer overrides, restoration of inherited buffers, and the existing scheduling workflow. Independent defensive review found no material issues and its two test gaps now have PostgreSQL coverage.
