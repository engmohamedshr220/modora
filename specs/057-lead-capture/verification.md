# P9.01 Verification

## Final gates

| Gate | Command | Result |
| --- | --- | --- |
| Backend lint, format, staging/OpenAPI contract, migration drift, Django database suite, plan access, runtime and worker probes | `bash scripts/verify-backend.sh` | Pass. 488 Django tests and 7 plan access tests passed; migrations applied and `makemigrations --check --dry-run` reported no drift. Runtime health and worker probes passed. |
| Frontend format, typecheck, lint, production build and full E2E suite | `cd frontend && npm run format:check && npm run typecheck && npm run lint && npm run build && npm run test:e2e` | Pass. 166 passed, 7 skipped across 173 tests. The focused lead suite passed 10/10, including Arabic RTL at 320px, scope separation, delayed mutations, denied reload and assignee page revocation. |
| Private same-origin local staging | `python3 scripts/verify-staging-local.py` | Pass. Migration, health, worker, authentication and live browser checks passed; disposable staging resources were removed. |

## Acceptance evidence

- Session and Bearer transports create leads; the Bearer path also verifies idempotent replay, `Location` detail retrieval and `no-store`.
- PostgreSQL tests cover transaction rollback, idempotency races, stale edits, scoped visibility, archived organization scopes and cross-workspace denial. A complete 26-row traversal verifies no repeated or missing lead IDs.
- Lead contact, notes and staff assignment values remain out of create receipts, audit metadata, event data and read-only role assignment options.
- Live staging validates create, assign, clear, stale edit reload, cross-workspace hiding, provider read-only behavior, and Arabic/English layouts at 320px and 1280px.
- Independent Sol review approved the final implementation after findings on idempotency authority ordering, archived picker entries, Unicode input, malformed JSON, DDD boundaries, dependency failures, revoked assignee requests and the OpenAPI `Location` response were resolved.

## Notes

The Vite production build reports the existing JavaScript chunk-size warning (>500 kB). It does not fail the build. No production systems were accessed, and no commit or deployment was made.
