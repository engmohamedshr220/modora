# P4–P8 verification report

## Scope

Verified on 2026-12-26 UTC against the `feat/teams-and-locations` working tree based on `9e1267e`, including the in-progress P6–P8 code. The acceptance criteria come from the [project status](project-status.md) and the [feature roadmap](roadmap.md). The database, cache, worker, scheduler, reviewer credentials and booking data were disposable and local.

## Phase results

| Phase | Verification and remaining release evidence |
| --- | --- |
| **P4 · Appointment scheduling** | The local exit checks passed across two runs. Live Chromium and PostgreSQL verified weekly hours, policy and buffers, location-time availability, English guest booking, Arabic signed-in requests and dashboard booking. A dashboard submission and concurrent API request for the same slot returned one `201` and one `409`. The winner was readable and the slot disappeared from availability. A separate worker run reconciled signed deliveries for all eight appointment event types against the PostgreSQL outbox. The backend suite also covers calendar/history and notification delivery behavior. |
| **P5 · First production release** | P5.07 passed in one disposable run from registration to signed webhook delivery. Local staging also verified plan access, audit history, public offering labels and a synthetic waitlist registration. Disposable PostgreSQL recovered the expected row from both OpenSSL and GPG backups. Alert evaluation and rollback preflight passed. P5.08 requires an authorized deployment, release rollback rehearsal and production health evidence. |
| **P6 · Teams and locations** | The PostgreSQL exit suite covers receptionist revocation during use, branch and department scope, and shared-provider scheduling across workspaces without exposing the other workspace's details. Browser regression coverage uses mocked APIs. |
| **P7 · Exclusive resources** | The PostgreSQL venue exit suite covers exactly one winner when two providers compete for the same resource, atomic rollback on resource conflict, and deactivation racing a reservation. Browser regression covers resource workflows with mocked APIs. |
| **P8 · Capacity reservations** | The PostgreSQL training-session exit suite covers final-seat contention, retry, expiry, confirmation and release. Live Docker staging also let Celery Beat and the worker expire a seeded hold, restore two seats, and record exactly one expiry event and one audit entry. Browser regression covers bilingual occurrence and capacity hold screens with mocked APIs. |

## Defects corrected

| Finding | Change |
| --- | --- |
| P5.02 owner plan reads returned HTTP `500` under the real session service. | Wired the plan service to the existing session APIs, including in-transaction session validation for updates and `503` handling when session storage is unavailable. Added the previously undiscovered plan tests to the backend gate and used valid identity fixtures. |
| P5.03 phone redaction could alter a legitimate workspace UUID. | Validated and preserved the typed UUID in support summaries. Added deterministic coverage for a UUID with numeric groups and invalid input. |
| Several P5 API paths fell through the private staging proxy to the frontend page. | Routed metrics, plan access, audit history, support inspection, offerings and waitlist to Django. Protected the staging reviewer boundary with a proxy contract test. |
| P5.05 granted workspace-wide funnel access through ordinary appointment reads. | Restricted session access to the active owner and introduced the documented `workspace_metrics:read` bearer scope. Migration `0015` expands the mask without changing existing bits. External clients that read metrics must issue a credential with the new scope. |
| P5.06 restore passed encrypted bytes directly to `pg_restore`. Backup and restore also had failure and checksum edge cases. | Restore now verifies the selected archive's checksum, decrypts GPG or OpenSSL backups into a private temporary directory and applies the archive in a single transaction. Backup stages plaintext privately and cleans it up on encryption failure. |
| P8.03 scheduled expiry was configured in Django while standard Compose started only a worker. | Added one dedicated Beat service to the Compose stack and verified that it publishes an expiry processed by the worker without an API read or write triggering lazy expiry. |

## Release decision

The solo appointment scenario has local acceptance evidence. Its production status remains pending P5.08. Hosted CI, the authorized staging rehearsal, production email delivery and actual image rollback remain separate release checks.

## P5.07 solo appointment acceptance

The 2026-12-26 UTC run used Chromium, Docker Compose, PostgreSQL 17, Redis, a Celery worker,
and Mailpit. It used one verified owner and one new workspace from registration
through delivery reconciliation.

- The owner completed real email verification through Mailpit, signed in, created the workspace, saved and resumed an onboarding draft, and confirmed both eligible modules. The verifier granted the Appointment Booking entitlement through the existing operator command, configured the catalog and booking policy through application APIs, and published the bilingual profile from the dashboard.
- An Arabic guest at 320 px and an English guest at desktop width requested separate slots through the public profile. The dashboard showed two pending requests. The owner confirmed, checked in and completed one appointment and declined the other.
- A separate Bearer client read both appointment records, the daily summary and workspace funnel metrics. The states, one completed count and the onboarding, publishing, first-created and first-completed milestones agreed. The metrics included neither guest contact data nor appointment IDs.
- A loopback HTTP receiver checked the signatures over the exact raw payloads and reconciled eight unique event IDs with successful delivery history. The events covered onboarding, publishing, two creations, confirmation, decline, check-in and completion. Retrying the completion replay request with the same API idempotency key yielded one redelivery with the original `Modora-Event-Id` and identical body. The owner signed out, and the verifier removed the Compose project and database volume.

Reproduce the run with `python3 scripts/verify-registration-local.py --solo-appointment`.

The separate `--workspace` regression walkthrough failed while selecting the Dubai time zone in its second settings tab. The same failure occurred with the original browser runner from `9e1267e`. P5.07 workspace creation and onboarding passed in the dedicated run.

## Commands and test boundaries

| Command or check | Result |
| --- | --- |
| `bash scripts/verify-backend.sh` | 464 Django tests, seven plan-access tests, 17 OpenAPI tests and 17 staging contract tests passed. Ruff, migration drift, fresh migration, web health and worker smoke passed in isolated Docker Compose. |
| `python3 scripts/verify-staging-local.py` | Seven live Chromium checks passed, including six scheduling and booking checks. The rehearsal verified migration failure handling, web health, Celery worker execution, persisted public bookings and scheduled hold expiry. |
| `python3 scripts/verify-registration-local.py` | Live account registration and test mail passed at desktop and mobile widths in English and Arabic. The verifier confirmed six synthetic accounts and removed its Compose project. |
| Frontend `format:check`, `lint`, `typecheck`, `build` and `test:e2e -- --workers=4` | Passed with Node.js 24.24.0. The Vite preview run reported 156 passed and six staging-only skips. Those six ran in live staging. The build reported a JavaScript bundle size warning. |
| Disposable PostgreSQL 17 and Redis webhook probe | A real Celery worker delivered 10 signed receipts covering creation, confirmation, decline, reschedule, cancellation, check-in, completion and no-show. The loopback receiver checked the raw-body HMAC and event IDs against the outbox. Bearer replay produced one creation event for that appointment, and the final API status and completed count agreed. |
| `python3 scripts/ops/verify_release_readiness.py` and `python -m pytest tests/test_ops_scripts.py` | Static checklist passed and six tests passed. Disposable OpenSSL and GPG restores recovered a synthetic row in 1–3 seconds. These timings are a functional smoke measurement. The drill rejected tampering and a mismatched sidecar, restored plain and relocated archives, and confirmed that a failed encryption left no dump. |
| Gitleaks, pip-audit, ShellCheck, Hadolint and `git diff --check` | No secrets or known vulnerabilities reported in the pinned Python runtime dependencies. The relevant shell scripts, Dockerfiles and diff passed their checks. |
