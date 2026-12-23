# Modora progress and release evidence

[Feature roadmap](roadmap.md) · [Development environment](development.md)

**Baseline review** 2026-12-20\
**Current phase** P1.08 scoped audit history implemented and locally verified.\
**Next delivery gate** Complete hosted P0.04 acceptance and the authorized staging rehearsal. P0.01 owner review remains pending.\
**Locally verified identity work** [P1.01 Register and verify an account](../specs/005-account-registration/spec.md), [P1.02 Sign in, expire and revoke sessions](../specs/006-account-sessions/spec.md) and [P1.03 Recover account access](../specs/007-account-recovery/spec.md) have local acceptance evidence below.\
**Locally verified workspace settings** [P1.05 Manage workspace locale, currency and time zone](../specs/009-workspace-settings/spec.md) has local acceptance evidence below.\
**Production availability** No scenario has release evidence yet.

## Completed setup

| Item | Evidence | Verification boundary |
| --- | --- | --- |
| Local repository initialized | Git status shows an unborn main branch | No initial commit at review |
| Repository guidance and architecture recorded | [Architecture](architecture.md) and local references (`AI_ENVIRONMENT_SETUP_REPORT.md`, `AGENTS.md` and project skills) | Documentation present |
| Tool configuration prepared | pyproject.toml, .pre-commit-config.yaml and .specify/ | Configuration present, execution pending |
| Feature sequence and release tracking documented | [Roadmap](roadmap.md) and this ledger | Planning only |

The local backend runtime is verified under P0.02. Product APIs, webhooks and production deployment remain outside the current verified scope.

## How to update this ledger

- Update the relevant row in the same change as the feature. Use Planned, In progress, Blocked, Implemented or Verified. Record a blocker and the next action when work stops.
- Component cells start at “—” (unassessed). Use Pending, Built, Pass or Fail. Use N/A with a reason for inapplicable components. A scenario always requires UI, API and webhook evidence.
- For Verified, require passing applicable checks and dated evidence with the spec, revision, test command or CI run, environment and result. Link partial evidence as work progresses. Reopen rows when a regression invalidates a pass.
- Record deployment separately per scenario. Only mark Live after the roadmap release checks pass and an authorized deployment is verified. Add a row for each new example, including examples that reuse existing features.

## Scenario releases

| Scenario | Required features | UI | External client | Signed receiver | Recovery and isolation | Deployment evidence | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Solo appointments, private clinic administration | P0–P5 | — | — | — | — | — | — | Planned |

## Feature ledger

### P0 — Engineering baseline

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P0.01 | Domain vocabulary, ownership boundaries, initial ERD and contract conventions | Implemented | Pass | N/A (documentation) | Pass | Pass | N/A (review-based) | Documentation review and mechanical checks passed; product owner review of proposed Arabic terms remains pending. |
| P0.02 | Local Django, PostgreSQL, Redis and worker runtime | Verified | Pass | N/A (backend runtime) | N/A (local health endpoint only) | N/A (runtime) | Pass | SC-001–SC-004 passed on disposable ARM64 Compose projects. |
| P0.03 | React shell with Arabic, English and bidirectional layout | Verified | N/A (browser-only) | Pass | N/A (no API) | N/A (no events) | Pass | [Evidence](#p003-frontend-evidence). SC-001–SC-004 passed. |
| P0.04 | CI, migrations, integration test database and isolated staging | Implemented | Pass | N/A (existing shell used for smoke) | N/A (infrastructure) | N/A (infrastructure) | Pass | [Local evidence](#p004-ci-and-staging-evidence). Hosted protection and canonical staging acceptance remain pending. |

### P1 — Identity and tenancy

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1.01 | Register and verify an account | Planned | — | — | — | N/A (platform identity) | — | [Specification](../specs/005-account-registration/spec.md) and [requirements checklist](../specs/005-account-registration/checklists/requirements.md). [Plan](../specs/005-account-registration/plan.md) and [tasks](../specs/005-account-registration/tasks.md) complete. P0 exit check remains open. |
| P1.02 | Sign in, expire and revoke sessions | Locally verified | Platform sessions and cleanup | Bilingual sign-in and account | Session API | N/A (platform identity) | PostgreSQL, Redis and Chromium | [Specification](../specs/006-account-sessions/spec.md), [plan](../specs/006-account-sessions/plan.md) and [tasks](../specs/006-account-sessions/tasks.md) complete. P0 delivery gate remains open. |
| P1.03 | Recover account access | Locally verified | Recovery and durable delivery | Bilingual recovery | Recovery API | N/A (platform identity) | PostgreSQL, Redis, Chromium and Mailpit | [Evidence](#p103-account-recovery-evidence), [specification](../specs/007-account-recovery/spec.md) and [tasks](../specs/007-account-recovery/tasks.md). P0 delivery gate remains open. |
| P1.04 | Create one owned workspace with safe retries | Locally verified | Ownership, receipts and event | Bilingual workspace setup | Private create and owner read | Local event recorded. Signed delivery is P2. | PostgreSQL, Redis and Chromium | [Evidence](#p104-workspace-provisioning-evidence). [Spec](../specs/008-workspace-provisioning/spec.md), [plan](../specs/008-workspace-provisioning/plan.md) and [tasks](../specs/008-workspace-provisioning/tasks.md). P0 delivery gate remains open. |
| P1.05 | Manage locale, currency and time zone | Planned | — | — | — | Transactional update event planned. Signed delivery is P2. | — | [Spec](../specs/009-workspace-settings/spec.md), [plan](../specs/009-workspace-settings/plan.md) and [tasks](../specs/009-workspace-settings/tasks.md). |
| P1.06 | Resolve membership and role permissions | Locally verified | Shared workspace role rules and scoped membership checks | Pass | Existing private discovery and settings routes | Settings edits retain the P1.05 event. | PostgreSQL, Redis and Chromium | [Evidence](#p106-membership-and-role-permission-evidence). [Spec](../specs/010-membership-permissions/spec.md), [plan](../specs/010-membership-permissions/plan.md) and [tasks](../specs/010-membership-permissions/tasks.md). |
| P1.07 | Check module entitlements and limits | Planned | Scoped grant storage, module decisions and transactional capacity checks | Existing core workspace flows | Workspaces application contract | N/A (checks have no event) | Pending | [Spec](../specs/011-module-entitlements/spec.md), [plan](../specs/011-module-entitlements/plan.md) and [tasks](../specs/011-module-entitlements/tasks.md). |
| P1.08 | Record scoped audit history | Locally verified | Workspace-scoped creation and settings audit entries | Existing workspace flows | Internal capture | Existing creation and settings events | PostgreSQL and Redis | [Evidence](#p108-scoped-audit-history-evidence). [Spec](../specs/012-scoped-audit-history/spec.md), [plan](../specs/012-scoped-audit-history/plan.md) and [tasks](../specs/012-scoped-audit-history/tasks.md). |

### P2 — Developer access and event delivery

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P2.01 | Issue, scope, rotate and revoke workspace credentials | Planned | Scoped credentials and private lifecycle history | Bilingual owner management | Bearer self-inspection | Private lifecycle history | Pending | [Spec](../specs/013-workspace-credentials/spec.md), [plan](../specs/013-workspace-credentials/plan.md), and [tasks](../specs/013-workspace-credentials/tasks.md). |
| P2.02 | Publish versioned OpenAPI, error and pagination contracts | Planned | — | — | — | — | — | — |
| P2.03 | Enforce shared rate limits and idempotent writes | Planned | — | — | — | — | — | — |
| P2.04 | Manage endpoint subscriptions and signing secrets | Planned | — | — | — | — | — | — |
| P2.05 | Persist committed events and retry signed deliveries | Planned | — | — | — | — | — | — |
| P2.06 | Inspect failures and replay authorized events | Planned | — | — | — | — | — | — |
| P2.07 | Provide isolated sandbox, test data and developer quickstart | Planned | — | — | — | — | — | — |
| P2.08 | Integrate workspace settings end to end | Planned | — | — | — | — | — | — |

### P3 — Business setup

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P3.01 | Manage a professional profile | Planned | — | — | — | — | — | — |
| P3.02 | Configure a service location | Planned | — | — | — | — | — | — |
| P3.03 | Define services, price and duration | Planned | — | — | — | — | — | — |
| P3.04 | Assign providers to services and locations | Planned | — | — | — | — | — | — |
| P3.05 | Manage scoped customer contacts and identity rules | Planned | — | — | — | — | — | — |
| P3.06 | Save, resume and confirm onboarding with eligible modules | Planned | — | — | — | — | — | — |
| P3.07 | Preview, publish and unpublish a public profile | Planned | — | — | — | — | — | — |

### P4 — Appointment scheduling

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P4.01 | Set weekly provider hours | Planned | — | — | — | — | — | — |
| P4.02 | Apply breaks, holidays and exceptions | Planned | — | — | — | — | — | — |
| P4.03 | Configure buffers and booking policies | Planned | — | — | — | — | — | — |
| P4.04 | Query availability in the location time zone | Planned | — | — | — | — | — | — |
| P4.05 | Reserve an exclusive appointment atomically | Planned | — | — | — | — | — | — |
| P4.06 | Record an appointment from the dashboard | Planned | — | — | — | — | — | — |
| P4.07 | Accept public bookings under the selected identity policy | Planned | — | — | — | — | — | — |
| P4.08 | Confirm or decline eligible requests | Planned | — | — | — | — | — | — |
| P4.09 | Reschedule without losing the original slot on failure | Planned | — | — | — | — | — | — |
| P4.10 | Cancel and release availability once | Planned | — | — | — | — | — | — |
| P4.11 | Record attendance, completion and no-show | Planned | — | — | — | — | — | — |
| P4.12 | View calendar and booking history | Planned | — | — | — | — | — | — |
| P4.13 | Send authorized transactional confirmations | Planned | — | — | — | — | — | — |

### P5 — First production release

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P5.01 | Show daily bookings and next actions | Planned | — | — | — | — | — | — |
| P5.02 | Manage plan access and enforce usage limits | Planned | — | — | — | — | — | — |
| P5.03 | Operate support and administration with audited access | Planned | — | — | — | — | — | — |
| P5.04 | Publish bilingual landing page, availability labels and opt-in waitlist | Planned | — | — | — | — | — | — |
| P5.05 | Measure onboarding and first completed booking | Planned | — | — | — | — | — | — |
| P5.06 | Exercise alerts, backups, restore and rollback | Planned | — | — | — | — | — | — |
| P5.07 | Run the solo appointment scenario through UI and external client | Planned | — | — | — | — | — | — |
| P5.08 | Deploy an authorized release and verify production health | Planned | — | — | — | — | — | — |

### P6 — Teams and locations

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P6.01 | Invite and revoke staff | Planned | — | — | — | — | — | — |
| P6.02 | Scope roles by branch and department | Planned | — | — | — | — | — | — |
| P6.03 | Coordinate schedules across authorized locations | Planned | — | — | — | — | — | — |

### P7 — Exclusive resources

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P7.01 | Register bookable resources | Planned | — | — | — | — | — | — |
| P7.02 | Reserve rooms, courts or equipment with required providers | Planned | — | — | — | — | — | — |

### P8 — Capacity reservations

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P8.01 | Define departures or session occurrences | Planned | — | — | — | — | — | — |
| P8.02 | Reserve quantities with expiring holds | Planned | — | — | — | — | — | — |
| P8.03 | Confirm, expire or release seats atomically | Planned | — | — | — | — | — | — |

### P9 — Sales workflows

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P9.01 | Capture leads | Planned | — | — | — | — | — | — |
| P9.02 | Move deals through a pipeline | Planned | — | — | — | — | — | — |
| P9.03 | Assign follow-ups | Planned | — | — | — | — | — | — |

### P10 — Payments and billing

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P10.01 | Initiate provider-neutral checkout | Planned | — | — | — | — | — | — |
| P10.02 | Verify provider callbacks and reconcile unknown outcomes | Planned | — | — | — | — | — | — |
| P10.03 | Handle refunds | Planned | — | — | — | — | — | — |
| P10.04 | Issue billing records | Planned | — | — | — | — | — | — |

### P11 — Menus and orders

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P11.01 | Publish menu items and availability | Planned | — | — | — | — | — | — |
| P11.02 | Submit an order with price snapshots | Planned | — | — | — | — | — | — |
| P11.03 | Process and complete orders | Planned | — | — | — | — | — | — |

### P12 — Cases and documents

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P12.01 | Manage cases and parties | Planned | — | — | — | — | — | — |
| P12.02 | Authorize private document access | Planned | — | — | — | — | — | — |
| P12.03 | Track tasks and deadlines | Planned | — | — | — | — | — | — |

### P13 — Organization scheduling

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P13.01 | Manage departments and provider assignments | Planned | — | — | — | — | — | — |
| P13.02 | Authorize cross-workspace free/busy sharing | Planned | — | — | — | — | — | — |
| P13.03 | Coordinate rooms, transfers and waitlists | Planned | — | — | — | — | — | — |

## Dependencies and open decisions

- P0 requires a reproducible PostgreSQL and Redis environment, frontend checks and CI. The initialization report records these as pending.
- P2 requires a credential model and documented scopes. Verify the complete sandbox path before relying on it in P3.
- P4 requires decisions on guest identity, approval, slot consumption, expiry and cancellation policy.
- P5 requires launch packaging, access limits and commercial terms. Confirm each advertised workflow against the release checklist.
- P10 requires verified XCash and Easy Cash provider specifications for their respective adapters. This dependency is local to payment work.
- The initialization report flags a global StitchMCP credential for manual rotation and remediation. Resolution is unverified.

## Evidence log

| Date | IDs | Revision or run | Environment and check | Result and remaining work |
| --- | --- | --- | --- | --- |
| 2026-12-20 | Setup | Local working tree | Repository inventory and Git status | Guidance and configuration present. Product implementation and runtime verification pending. |
| 2026-12-21 | P0.01 | Branch `001-domain-foundation` | Spec Kit plan: research, data model, contract conventions, quickstart | Planning artifacts complete; review walkthrough and publication to `docs/` pending. |
| 2026-12-22 | P0.01 | Branch `001-domain-foundation` | [Domain model](domain-model.md), [contract conventions](contract-conventions.md), [ADR 0002](decisions/0002-domain-ownership-and-contract-conventions.md); SC-001–SC-005 documentation review, six Mermaid renders, marker and event-name searches, gitleaks | Checks passed; Arabic glossary terms and independent owner review pending. |
| 2026-12-22 | P0.02 | Working tree based on 35eb999, branch 001-domain-foundation | [Spec](../specs/002-local-runtime/spec.md), [development guide](development.md). macOS ARM64, Docker Desktop 4.100.1, Compose 5.7.1. Disposable projects with synthetic data. | SC-001–SC-004 passed. Runtime evidence follows. |

### P0.02 runtime evidence

| Check | Command or exercise | Result |
| --- | --- | --- |
| SC-001 | Fresh workspace docker compose up --build --wait --wait-timeout 300, docker compose exec -T web python manage.py migrate --check | Build and startup took 12.8 seconds including build. Health returned 200 and no migrations were pending. makemigrations --check --dry-run passed. |
| SC-002 | docker compose exec -T web python -m modora.runtime_smoke with worker running, stopped and restored | Exit 0 in 2.91s, exit 1 in 22.84s, exit 0 in 1.97s. Each run used a fresh probe. |
| SC-003 | Insert synthetic PostgreSQL marker, docker compose down, restart, query and remove marker | Marker persisted across teardown and restart. |
| SC-004 | Override migration command to exit 1 in a disposable project; stop and restore PostgreSQL and Redis separately | Migration exited 1 and web and worker remained created. Each outage returned 503 and recovery returned 200. |
| SC-004 | Omit required setting, occupy web port, restart on configured alternate port, inspect published ports | Setting rejected by name, bind error identified, alternate port succeeded. Only web published a port on 127.0.0.1. |
| Quality gates | docker compose config --quiet, hadolint Dockerfile, uv lock --check, ruff check ., ruff format --check ., pre-commit run --all-files, pre-commit on implementation files, gitleaks detect --no-git --source . --redact | Passed. No shell scripts were introduced. |
| Dependency audit | Export locked runtime and development groups with uv export --locked --all-groups, then run pip-audit --disable-pip --no-deps on the pinned requirements | No known vulnerabilities found after updating DRF to 3.18.3. |

### P0.03 frontend evidence

2026-12-22, working tree based on `35eb999` on branch `003-bilingual-react-shell`. [Spec](../specs/003-bilingual-react-shell/spec.md) · [Plan](../specs/003-bilingual-react-shell/plan.md) · [Tasks](../specs/003-bilingual-react-shell/tasks.md) · [Quickstart](../specs/003-bilingual-react-shell/quickstart.md).

macOS 27.0.1 ARM64, Node 24.24.0, npm 11.21.3, Playwright Chromium 161.0.8219.4. The backend was not required for any shell check. A fresh temporary copy of the frontend and guide was used for the installation walkthrough.

| Check | Command or exercise | Result |
| --- | --- | --- |
| SC-001 | `npm run build` and `npm run test:e2e` | Passed. Keyboard switches updated title, language, direction, heading and pressed state without navigation. Requests stayed on the preview origin. |
| SC-002 | Browser suite at 320 and 1280 CSS pixels, visual review of both languages, Chromium accessibility tree and computed styles | Layout mirrored at desktop and reflowed at 320 without overflow. Focus remained visible, controls measured at least 44 × 44 CSS pixels, and the tree exposed localized group names and pressed states. Text contrast measured at least 10.91:1 on buttons, focus outline 8.35:1 on white. In an isolated Debian ARM64 container, Orca 43.1 with Chromium 156.0.8078.159 reported the localized group, English and العربية toggle buttons, pressed states and the Arabic heading. Keyboard focus and switching were exercised at desktop width. Orca speech output was inspected in its debug log. The visual review covered both 320 and 1280 CSS pixels. |
| SC-003 | `npm run test:e2e` | Passed saved precedence, ordered regional preferences, invalid and empty values, reload, reopen, active selection and storage failure cases. |
| SC-004 | Fresh-copy `npm ci`, `npx playwright install chromium`, `npm run format:check`, `npm run lint`, `npm run typecheck`, `npm run build`, `npm run test:e2e` | All five checks passed, including 14 Chromium tests. Dev returned HTTP 200 on loopback, rejected an occupied port and started on the alternate port. npm reported an optional fsevents install-script warning. |

### P0.04 CI and staging evidence

2026-12-22, macOS ARM64, Docker Engine 29.9.3, Compose 5.7.1, Python 3.12, uv 0.10.0, Node 24.24.0. [Spec](../specs/004-ci-isolated-staging/spec.md) · [Tasks](../specs/004-ci-isolated-staging/tasks.md) · [Runbook](development.md#p004-ci-and-isolated-staging).

The clean source snapshot used working-tree files with generated directories and private environment files excluded. Its sorted path-and-content SHA256 was `828fe4bbc1cdbd6a70b97e8f593496dcf02aa61b54de5cec3e16eef56dfa7efa`, based on Git commit `35eb99902436ed2b67611f9060d873ca9a5b8199`. This identifies the local snapshot. A committed candidate and hosted run remain pending.

| Check | Command or exercise | Result |
| --- | --- | --- |
| SC-001 | Clean snapshot, `bash scripts/verify-backend.sh`, locked npm install, Playwright install, frontend format, lint, typecheck, build and browser suite | Passed. Backend checks included 13 staging contract tests and 2 PostgreSQL tests. All 14 Chromium tests passed. |
| SC-001 | `bash scripts/required-result.sh` with success, failure, cancelled, skipped and missing dependency results | Both successes returned 0. Each non-success returned 1. Hosted merge enforcement remains untested. |
| SC-002 | Fresh migration, model drift check, historical fixture upgrade and independent PostgreSQL connection | Passed. The committed marker was visible, the rolled-back marker was absent, the historical row survived the upgrade and the rerun plan was empty. |
| SC-002 | `python3 scripts/exercise-backend.py` with disposable model drift, failing fixture migration and unavailable database | Each returned nonzero at `model-drift`, `database-tests` and `database-readiness` respectively. No owned containers, networks or volumes remained. |
| SC-003 | Overlapping backend verifications with distinct synthetic markers; interrupt one while the other is active | Each read its own marker. The interrupted project was removed, the peer retained its marker and completed successfully, and both projects were cleaned. |
| SC-004 | `python3 scripts/verify-staging-local.py` with generated credentials and private Compose project | Migration, web health, worker probe, authenticated English–Arabic–English browser check and unauthenticated 401 passed. A failing migration withheld startup. Simulated failed smoke withheld readiness. Owned resources were removed. |
| SC-004 | Local staging CLI with synthetic CI metadata, private-file permissions and invalid project ID | Wrong revision, permissive configuration and invalid project ID were rejected. Effective configuration checks rejected external database targets, host networking, extra ports and unexpected mounts. Canonical admission and authorized rehearsal remain pending. |
| Quality gates | Ruff check and format, ShellCheck, Hadolint on both Dockerfiles, Gitleaks, pre-commit and locked pip-audit | Passed. Pre-commit also ran on the new untracked implementation files explicitly. Pip-audit reported no known vulnerabilities. |

The Git checkout has no remote. Strict protection, real failed and cancelled hosted runs, and an authorized rehearsal of a passing canonical main SHA require a configured GitHub repository and operator access. T011, T026 and T029 remain open. P0.04 is implemented with local evidence and awaits full verification.

## P1.01 account registration evidence

Local working tree based on `35eb999`, checked 2026-12-22:

- `bash scripts/verify-backend.sh`: passed on local Docker PostgreSQL 17 and Redis 7; 24 Django tests, 14 staging contract tests, migration drift and runtime probes passed.
- Frontend with Node 24.24.0: `npm run format:check`, `npm run lint`, `npm run typecheck`, `npm run build` and `npm run test:e2e -- --workers=4` passed; 19 Chromium tests used API fixtures for registration.
- `uv run ruff check .`, `uv run ruff format --check .`, ShellCheck, Hadolint, and `gitleaks detect --no-git --source . --redact` passed. `pre-commit run --all-files` passed; explicit runs on the new Python and infrastructure files also passed.
- Locked runtime and development dependencies passed `uv run pip-audit --no-deps --disable-pip` after export with `uv export --locked --all-groups --no-hashes --format requirements-txt` and updating cryptography to 50.0.2.
- `python3 scripts/verify-staging-local.py` passed the disposable staging checks, including unauthenticated 401 and authenticated registration 503. The code graph and import review confirmed API and task delegation through wiring and framework independent domain rules.

### P1.01 live acceptance

`npm exec --yes --package=node@24.24.0 -- python3 scripts/verify-registration-local.py`
passed on the local Docker engine with real PostgreSQL, Redis, Celery, SMTP
and Chromium. The owned project was removed afterward.

| Criterion | Result |
| --- | --- |
| SC-001 | Four successful browser registrations: EN 320px 2273ms, EN 1280px 675ms, AR 320px 695ms, AR 1280px 720ms. Timings include opening the page, receiving mail and completing. Each checked direction, mail language and absence of a session cookie. |
| SC-002 | Live address correction, wrong code, password correction, confirmed SMTP failure, retry and resend passed. PostgreSQL tests covered expiry at the deadline and failed replacement. |
| SC-003 | Six total verified accounts and six credentials, zero sessions. PostgreSQL contention and rollback tests passed; contract tests verified existing credentials and verification state stayed unchanged. No workspace creation path is present. |
| SC-004 | Shared Redis process tests, unavailable Redis tests, transport guards and redacted receipt tests passed. Staging proxy authentication checks passed. |

### P0 delivery prerequisite

Review of [P0.04 tasks](../specs/004-ci-isolated-staging/tasks.md) confirms
T011, T026 and T029 remain open. Hosted branch protection, a passing canonical
main run and an authorized staging rehearsal still require operator evidence.
P1.01 delivery remains gated on that acceptance.


## P1.02 account sessions evidence

2026-12-23, macOS ARM64, Docker Engine 29.9.3, Compose 5.7.1, Python 3.12,
uv 0.10.0 and Node 24.24.0. [Specification](../specs/006-account-sessions/spec.md)
and [tasks](../specs/006-account-sessions/tasks.md).

The uncommitted working tree is based on `35eb99902436ed2b67611f9060d873ca9a5b8199`.
The sorted path and content SHA256 for the identity Python files, frontend
source, tests and scripts, settings, Compose files, env example and migration
and local verification scripts was
`49d0194679ae8c6b10cad3d4254a6c859c0f16605967fddf33e4de2438659476`.
This is local evidence, not a hosted revision or production TLS verification.

| Criterion | Command or exercise | Result |
| --- | --- | --- |
| SC-001 | `python3 scripts/verify-registration-local.py --sessions` with pinned Node | Passed English and Arabic at 320 and 1280 pixels, keyboard sign-in, reload and cookie checks. Four combinations and three independent contexts passed. |
| SC-002 | `bash scripts/verify-backend.sh` | Passed 45 Django tests, including strict deadline boundaries, capped activity, passive reads and bounded cleanup on PostgreSQL. |
| SC-003 | Live session walkthrough and PostgreSQL concurrency tests | Current-only sign-out, confirmed all-session revocation, unrelated-account access, both activity/revocation orderings and old-password issuance rejection passed. |
| SC-004 | Backend gate and registration walkthrough with and without `--sessions` | Shared Redis process limits, outage handling, CSRF, migration upgrades and signed-out registration passed. Both live runs left six accounts, six credentials and zero sessions. |
| Browser and staging | Frontend `npm ci`, Chromium install, format, lint, typecheck, build and `npm run test:e2e`; `python3 scripts/verify-staging-local.py` | All 29 fixture-based Chromium tests passed. Disposable staging verified reviewer authentication, CSRF bootstrap, private backend and existing smoke checks. Owned resources were removed. |
| Quality | `pre-commit run --all-files`, explicit pre-commit on changed Python files, Ruff and Gitleaks | Passed. The all-files hook skips untracked Python files, so the explicit run covered them. Gitleaks scanned the working tree without findings. |

Hosted P0.04 branch protection, canonical CI and authorized staging rehearsal
remain open. The local loopback walkthrough does not verify production TLS.

## P1.03 account recovery evidence

2026-12-23, macOS ARM64, Docker Engine 29.9.3, Compose 5.7.1, Python 3.12,
Node 24.24.0. [Specification](../specs/007-account-recovery/spec.md) and
[implementation tasks](../specs/007-account-recovery/tasks.md).

The uncommitted working tree is based on
`35eb99902436ed2b67611f9060d873ca9a5b8199`. The sorted path and content
SHA256 for identity Python files, frontend source, tests and scripts,
settings, environment example, registration overlay, migration upgrade test
and local verification scripts is
`d702caed54b1bbc4dbb2be6633be40a0f3697b37048654342074829997c6647a`.
The digest includes each relative path and file content separated by null bytes.

| Criterion | Command or exercise | Result |
| --- | --- | --- |
| SC-001 | `python3 scripts/verify-registration-local.py --recovery` | Passed English and Arabic at 320 and 1280 pixels with Mailpit code and notice, normal sign-in using the new password and rejection of the old password. |
| SC-002 | Backend recovery behavior and delivery tests, browser fixtures and live replacement | Passed expiry, superseded and wrong-purpose codes, password correction, retry, address correction, interrupted mail and replacement. |
| SC-003 | PostgreSQL concurrency and rollback tests; live three-session recovery | Passed single-winner reset, stale issuance, both sign-in orderings, rollback and account-scoped revocation. The other account stayed signed in. Live runs ended with six accounts, six credentials and zero sessions. |
| SC-004 | Shared Redis and privacy tests in `bash scripts/verify-backend.sh` | Passed shared budgets, outage rejection, four account states in both locales and controlled 150 ms response padding. The backend gate passed 68 Django tests and 14 staging contract tests, with no migration drift. |
| SC-005 | Browser guard and redaction tests; `python3 scripts/verify-staging-local.py` | Passed CSRF, origin and workspace credential rejection, private reviewer access and existing staging checks. Recovery POST without CSRF was rejected. |
| Regression | `python3 scripts/verify-registration-local.py --sessions` | Passed four locale and viewport combinations and three browser contexts. Owned resources were removed. |
| Quality | Frontend `npm ci`, Chromium install, format, lint, typecheck, build and `npm run test:e2e` | Passed 35 Chromium tests. `pre-commit run --all-files` and explicit changed Python file checks passed. Ruff and Gitleaks passed. |

Hosted P0.04 acceptance and an authorized staging rehearsal remain open.
Production TLS, SMTP delivery and the hosted support mailbox remain unverified.

## P1.04 workspace provisioning evidence

2026-12-23, local working tree based on `35eb999`. Verification used invocation-owned disposable Compose projects, synthetic accounts, PostgreSQL, Redis, Mailpit, Vite and Chromium.

| Criterion | Local evidence |
| --- | --- |
| SC-001 | Bilingual create and reopen at 320 and 1280 pixels passed in Chromium and the live walkthrough. |
| SC-002 | PostgreSQL tests passed for matching and distinct keys, rollback after event insertion, owner constraint recovery and durable replay. |
| SC-003 | Enforced-CSRF tests, account isolation, expiry and revocation checks passed, including reset and revocation races in both orders. |
| SC-004 | Browser fixtures and live response loss verified retry and reopening. Live counts confirmed two workspaces, two active owner memberships, two events and two receipts, with zero sessions remaining. |
| SC-005 | Shared Redis limit and outage tests passed, including no writes on denial and continued owner reads. Browser cooldown and recovery passed. |

`bash scripts/verify-backend.sh` passed with 91 database/application tests and 15 staging contract tests. Migration drift, upgrade and runtime checks passed. The frontend format, lint, typecheck and build gates passed, along with 47 Chromium tests. `python3 scripts/verify-registration-local.py --workspace` and `python3 scripts/verify-staging-local.py` passed. `pre-commit run --all-files` passed with several hooks skipped because the application files remain untracked.

Hosted P0.04 acceptance and the authorized staging rehearsal remain separate release prerequisites. Signed event delivery remains P2 work.

## P1.05 workspace settings evidence

2026-12-23, local working tree based on `35eb999`. Verification used disposable Compose projects with PostgreSQL and Redis, synthetic accounts, Node 24, Vite and Chromium.

| Criterion | Local evidence |
| --- | --- |
| SC-001 | Bilingual settings reads, saves and reloads passed at 320 and 1280 CSS pixels. The live walkthrough saved settings in both languages. |
| SC-002 | Session, ownership and membership isolation tests passed. Inactive owner discovery conceals the resource. Live cross-account access was denied. |
| SC-003 | Validation, no-op, rollback after event insertion, stale versions and Redis failure tests passed. The live walkthrough verified four update events for four changes, with no duplicate after a lost response. |
| SC-004 | Independent PostgreSQL connections verified one winner per version, revocation ordering and lock timeout. Browser fixtures and the live two-tab walkthrough verified explicit review and resubmission. |
| SC-005 | Creation defaults and exact P1.04 replay remained intact after edits. Browser fixtures covered both directions and viewport widths. |

`bash scripts/verify-backend.sh` passed 107 database/application tests and 15 staging contract tests, migration checks and runtime probes. Frontend installation, Chromium installation, format, lint, typecheck and build passed, with 57 Chromium tests. `python3 scripts/verify-registration-local.py --workspace` verified two workspaces, two creation events, four update events and two receipts. `python3 scripts/verify-staging-local.py` passed the reviewer proxy checks.

`pre-commit run --all-files` passed with Python, shell and Docker hooks skipped because application files remain untracked. The backend gate checked Python formatting and lint separately. The repository secret scan and dependency audit found no issues.

Hosted P0.04 acceptance and the authorized staging rehearsal remain separate release prerequisites. Signed event delivery remains P2 work.

## P1.06 membership and role permission evidence

2026-12-23, local `010-membership-permissions` working tree based on `35eb999`. Verification used disposable ARM64 Docker Compose projects with PostgreSQL 17.7, Redis 7.4.7, synthetic accounts, Node 24.24.0 and Chromium.

| Criterion | Local evidence |
| --- | --- |
| SC-001 | An active owner with a membership elsewhere could discover, read and edit the owned workspace, with one Workspaces query per discovery or read after authentication. Member-only discovery returned the creation result. An edit recorded one event with the correct membership, and exact setup replay returned the original snapshot. |
| SC-002 | GET and PATCH returned the same hidden response as an unknown workspace across the membership and ownership denial cases in Arabic and English. Invalid sessions returned 401 and an authorization dependency outage returned 503. Denied requests recorded zero settings writes or events. |
| SC-003 | Independent PostgreSQL connections verified both commit orders. Deactivation before the locked check prevented the edit. With the save first, a competing nonblocking membership lock received PostgreSQL `55P03`. The winning edit recorded one event, and later access was denied with the session still active. |
| SC-004 | Arabic and English Chromium fixtures verified that a delayed save could not restore private data or the draft after same-session membership loss. Both interface directions also passed reads and edits at 320 and 1280 CSS pixels. |

`python3 -m unittest apps.workspaces.tests.test_permissions_policy` passed 2 tests. The initial `bash scripts/verify-backend.sh` baseline passed 107 Django tests. The final run passed 119 Django tests, 15 staging contract tests, migration and drift checks, and web and worker probes. Frontend format, lint, type check and build passed, along with 12 workspace settings Chromium tests and 59 tests in the full browser suite.

`python3 scripts/verify-registration-local.py --workspace` passed the live browser and Mailpit walkthrough. Its database checks confirmed two workspaces, two creation events, four update events attributed to owner memberships, two provisioning receipts and zero remaining sessions. The run removed its disposable project. This evidence is local.

`pre-commit run --all-files` passed its applicable hooks. A second run with explicit file paths passed Ruff, ShellCheck and Hadolint for the untracked feature Python files, the backend verification scripts and Dockerfile. The repository Gitleaks scan and the Python environment dependency audit passed.

## P1.07 module entitlements and limits evidence

2026-12-23, local `011-module-entitlements` working tree based on `35eb999`.
Verification used an invocation-owned disposable Docker Compose project,
PostgreSQL, Redis, Python 3.12 and synthetic workspaces.

| Criterion | Local evidence |
| --- | --- |
| SC-001 | Access tests passed for enabled, disabled, absent, unknown and other-workspace grants, with actor authorization before the entitlement check and dependency failure mapping. |
| SC-002 | Policy, constraint and capacity tests passed for exact, zero, lowered and exceeded limits, invalid inputs and scoped usage. |
| SC-003 | Independent PostgreSQL connections confirmed lock contention, one final-slot winner, rollback, committed disablement before consumption and separate workspace progress. |
| SC-004 | Migration upgrade preserved workspace records, receipt and events with zero grants. Core creation, discovery, settings and exact replay passed. |

`python3 -m unittest apps.workspaces.tests.test_entitlement_policy` passed 2 tests.
`bash scripts/verify-backend.sh` passed 131 Django tests, 15 staging contract
tests, Ruff, migration drift and runtime probes. `pre-commit run --all-files`
passed applicable hooks; file hooks skipped untracked files. Ruff was also run
explicitly against the workspace files and migration upgrade test. This is local
application contract evidence; no hosted or staging run was performed.

## P1.08 scoped audit history evidence

2026-12-23, local working tree on `013-workspace-credentials`, based on
`35eb999`. Verification used Python 3.12, an invocation owned disposable Docker
Compose project, PostgreSQL, Redis and synthetic workspaces.

| Criterion | Local evidence |
| --- | --- |
| SC-001 | Creation, replay and competing PostgreSQL requests produced one entry attributed to the new owner and original request. |
| SC-002 | Settings tests verified exact changed names, reversal, no-op and rejected requests. Concurrent submissions recorded only the winning change. |
| SC-003 | Both browser contracts returned sanitized 503 responses on insert failure. Failures after real inserts rolled back the mutation, event and audit; retries committed once. |
| SC-004 | Two workspace histories retained their own actor IDs and approved fields. Cross-workspace, inactive membership and revoked session requests appended nothing. |
| SC-005 | The additive migration preserved workspace, membership, entitlement, receipt and event values with no historical audit entries. A later settings change created one entry. |

`python3 -m unittest apps.workspaces.tests.test_audit_policy` passed 2 tests.
`bash scripts/verify-backend.sh` passed 144 Django tests, 15 staging contract
tests, Ruff, migration drift and runtime probes. `pre-commit run --all-files`
passed applicable hooks. The following command also checked the untracked
Python files:

```sh
PATH="$PWD/.venv/bin:$PATH" pre-commit run --files \
  apps/workspaces/models.py apps/workspaces/domain/audit.py \
  apps/workspaces/application/audit.py apps/workspaces/application/database.py \
  apps/workspaces/application/provisioning.py apps/workspaces/application/settings.py \
  apps/workspaces/application/entitlements.py \
  apps/workspaces/migrations/0003_workspaceauditentry.py \
  apps/workspaces/tests/test_audit.py apps/workspaces/tests/test_audit_policy.py \
  apps/workspaces/tests/test_provisioning_contract.py \
  apps/workspaces/tests/test_provisioning_concurrency.py \
  apps/workspaces/tests/test_settings.py apps/workspaces/tests/test_settings_contract.py \
  apps/workspaces/tests/test_settings_concurrency.py tests/test_migration_upgrade.py
```

This evidence covers local execution only.
