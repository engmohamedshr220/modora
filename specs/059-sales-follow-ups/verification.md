# P9.03 Verification

**Status:** Complete — independently reviewed by Sol.

## Implemented scope

- CRM owns the Deal-linked Follow-up aggregate, lifecycle, UTC due instant, private activity entries, and transactional audit/outbox recording.
- Owners and receptionists manage assignments and deadlines. Providers can read in-scope follow-ups and complete only their own assignments.
- Session and Bearer APIs enforce workspace, branch/department scope, RBAC, CRM entitlement, and explicit credential scopes. Writes use `If-Match`, durable idempotency keys, atomic activity/audit/event writes, and rollback on failure.
- The bilingual Deal detail and work queue support status/deal/assigned-to-me filters, signed cursor paging, current assignee paging, local wall-time entry with DST gap/overlap errors, and resolved-time display. CRM authority denials clear both follow-up views; session expiry also revalidates workspace data.
- Follow-up activity entries and event payloads omit titles, due times, and assignee labels.

## Verification evidence

- `bash scripts/verify-backend.sh` — passed: Ruff lint/format, migration drift and fresh migration checks, 570 PostgreSQL-backed Django tests, 7 plan-access tests, runtime health, and worker smoke.
- From `frontend/`: `npm run format:check`, `npm run lint`, `npm run typecheck`, and `npm run build` — passed.
- From `frontend/`: `npm run test:e2e` — 174 passed, 9 disposable-staging-only tests skipped.
- Focused follow-up browser coverage — 7 passed, including provider queue paging/completion with keyboard in English and Arabic at 320px and 1280px, keyboard assignment, DST offset selection, title-only edits that omit deadline fields, and a delayed denial racing a newer detail request.
- `python3 scripts/verify-staging-local.py` — passed. All 9 disposable staging browser checks passed, including lead conversion, follow-up creation, reassignment to a provider, provider completion, open-queue removal, cross-workspace 404, and private activity verification. Disposable services and records were removed.
- Independent read-only Sol architecture/security/concurrency/frontend review — approved with no open findings.

Vite reports the local Node.js runtime as 22.11.0, one patch below its 22.12.0 recommendation, and reports the existing production bundle over its 500 kB advisory threshold. The build exited successfully.
