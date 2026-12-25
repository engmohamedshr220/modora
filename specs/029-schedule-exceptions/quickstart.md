# Local verification

With an entitled workspace and assigned provider and location, set Monday split hours. Set a recurring break partially crossing one interval. Select a Monday and check the remaining effective hours. Apply custom hours to that date and verify they replace the usual hours. Close the whole location for the same day, then restore the holiday and provider rule. Verify the changed and inherited versions throughout.

Run `bash scripts/verify-backend.sh` and `python3 scripts/verify-staging-local.py`. In `frontend`, run `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run build`, and `npm run test:e2e`.

## Local evidence

On 2026-12-23 the isolated backend gate passed 265 PostgreSQL tests, 14 OpenAPI tests, 15 staging contract tests, migration checks, lint and formatting, health, and the worker probe. The database suite includes the direct first-write holiday race and independent read/write admission regression. Frontend lint, formatting, type checking and build passed on Node 24.24.0. The 99-test Chromium regression covered Arabic holiday editing at 320 pixels and stale-edit recovery. The staging-only browser test also passed separately through the running Django API and PostgreSQL. It exercised recurring break creation and removal, custom provider hours, location holiday precedence, and restoring inherited hours. Independent defensive review found no material issues.
