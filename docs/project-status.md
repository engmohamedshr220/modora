# Modora progress and release evidence

[Feature roadmap](roadmap.md) · [Development environment](development.md)

[P4–P8 verification report](p4-p8-verification-report.md) records the current local results, corrections, and open release gates for these phases.

**Baseline review** 2026-12-20\
**Current phase** Phase 8 (P8.01–P8.03) locally verified; P8 Exit Check passed.\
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
| Solo appointments, private clinic administration | P0–P5 | Local bilingual browser pass | Local Bearer API pass | Local signed receiver pass | Disposable Compose and recovery drill | Awaiting P5.08 authorization | Locally verified |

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
| P2.01 | Issue, scope, rotate and revoke workspace credentials | Locally verified | Scoped credentials and private lifecycle history | Bilingual owner management | Bearer self-inspection | Private lifecycle history | Passed | [Spec](../specs/013-workspace-credentials/spec.md), [plan](../specs/013-workspace-credentials/plan.md), and [tasks](../specs/013-workspace-credentials/tasks.md). |
| P2.02 | Publish versioned OpenAPI, error and pagination contracts | Locally verified | Shared `modora/api/` transport, pagination and OpenAPI 3.1.0 builder | N/A (API contract) | `GET /v1/openapi.json`, unified RFC 9457 AR/EN errors and `Modora-Request-Id` | N/A (contract) | 14 OpenAPI/drift tests, 167 DB tests, `gitleaks` | [Evidence](#p202-openapi-error-and-pagination-evidence). [Spec](../specs/014-openapi-contracts/spec.md), [plan](../specs/014-openapi-contracts/plan.md), and [tasks](../specs/014-openapi-contracts/tasks.md). |
| P2.03 | Enforce shared rate limits and idempotent writes | Locally verified | `SharedRateLimiter`, `IdempotencyRecord` (`0003`) and bounded cleanup task | N/A (shared backend) | Fail-closed `429`/`503` admission and durable replay contract | N/A (shared backend) | 179 DB tests (+12 P2.03), Redis, PostgreSQL concurrency | [Evidence](#p203-shared-rate-limits-and-idempotency-evidence). [Spec](../specs/015-rate-limits-idempotency/spec.md), [plan](../specs/015-rate-limits-idempotency/plan.md), and [tasks](../specs/015-rate-limits-idempotency/tasks.md). |
| P2.04 | Manage endpoint subscriptions and signing secrets | Locally verified | `WebhookEndpoint` & Fernet-encrypted `WebhookSigningSecret` (`0004`), SSRF guard | Bilingual AR/EN RTL/LTR management UI | 5 paths / 7 ops under `/v1/webhook_endpoints` | Subscriptions & 24h overlap rotation (delivery in P2.05) | 186 DB tests (+7 P2.04), 72 Playwright E2E (+6), `gitleaks` | [Evidence](#p204-webhook-subscriptions-evidence). [Spec](../specs/016-webhook-subscriptions/spec.md), [plan](../specs/016-webhook-subscriptions/plan.md), and [tasks](../specs/016-webhook-subscriptions/tasks.md). |
| P2.05 | Persist committed events and retry signed deliveries | Locally verified | Transactional outbox, `WebhookDelivery` & `WebhookDeliveryAttempt` (`0005`), IP-pinned HTTPS sender | N/A (background worker) | N/A (internal outbox) | Multi-secret `Modora-Signature`, exponential backoff, exhaustion & 30s sweep | 191 DB tests (+5 P2.05), 14 OpenAPI, 15 staging, `gitleaks` | [Evidence](#p205-event-delivery-and-retries-evidence). [Spec](../specs/017-event-delivery-retries/spec.md), [plan](../specs/017-event-delivery-retries/plan.md), and [tasks](../specs/017-event-delivery-retries/tasks.md). |
| P2.06 | Inspect failures and replay authorized events | Locally verified | `DeliveryHistoryService` reusing P2.03/P2.05 (zero new migrations) | Bilingual AR/EN RTL/LTR history & replay UI | 3 paths / 3 ops under `/v1/webhook_deliveries` | Idempotent replay preserving `event.id` and history | 192 DB tests, 14 OpenAPI (28 paths / 32 ops), 77 Playwright E2E (+5), `gitleaks` | [Evidence](#p206-delivery-inspection-and-replay-evidence). [Spec](../specs/018-delivery-inspection-replay/spec.md), [plan](../specs/018-delivery-inspection-replay/plan.md), and [tasks](../specs/018-delivery-inspection-replay/tasks.md). |
| P2.07 | Provide isolated sandbox, test data and developer quickstart | Locally verified | `seed_sandbox` guarded by `MODORA_SANDBOX_ENABLED=1` (zero new migrations) | N/A (CLI / docs) | Matches `/v1/openapi.json` | Quickstart includes HMAC-SHA256 verifier & loopback probe | 194 DB tests (+2 `test_seed_sandbox`), 14 OpenAPI, 15 staging, `gitleaks` | [Evidence](#p207-sandbox-and-developer-quickstart-evidence). [Spec](../specs/019-sandbox-quickstart/spec.md), [plan](../specs/019-sandbox-quickstart/plan.md), and [tasks](../specs/019-sandbox-quickstart/tasks.md). |
| P2.08 | Integrate workspace settings end to end | Locally verified | Dual-channel `/v1/workspaces/current` sharing `SettingsService` (zero new migrations) | EN/AR settings UI + `workspace-settings-cross-channel.spec.ts` | Session + Bearer (`workspace_settings:read`/`write`), `ETag`/`If-Match`, optional `Idempotency-Key` | `workspace.updated` with `actor.type`, signed delivery, retry & replay | 195 DB tests (+1 exit-check suite), 14 OpenAPI (28 paths / 32 ops), 15 staging, 81 Playwright E2E (+4), `gitleaks` | [Evidence](#p208-workspace-settings-e2e-and-p2-exit-check-evidence). [Spec](../specs/020-workspace-settings-e2e/spec.md), [plan](../specs/020-workspace-settings-e2e/plan.md), and [tasks](../specs/020-workspace-settings-e2e/tasks.md). |

### P3 — Business setup

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P3.01 | Manage a professional profile | Locally verified | `apps/catalog` (`ProfessionalProfile`, `0001_initial`, `0006_catalog_credential_scopes`) | Bilingual AR/EN RTL/LTR `WorkspaceProfile` | Dual-channel `GET`/`PATCH /v1/profile`, `ETag`/`If-Match`, optional `Idempotency-Key` | `profile.updated` transactional event | 208 DB tests, 14 OpenAPI (29 paths / 34 ops), 15 staging, `ruff`, Playwright E2E | 2026-12-23: `bash scripts/verify-backend.sh` passed. [Spec](../specs/021-professional-profile/spec.md), [plan](../specs/021-professional-profile/plan.md), and [tasks](../specs/021-professional-profile/tasks.md). |
| P3.02 | Configure a service location | Locally verified | `apps/catalog` (`Location`, `0002_location`, `zoneinfo` validation, `lock_workspace`, local `_database_failure`) | Bilingual AR/EN RTL/LTR `WorkspaceLocations` | Dual-channel `GET`/`POST /v1/locations` (cursor pagination + filters), `GET`/`PATCH /v1/locations/{id}` (`ETag`/`If-Match`, optional `Idempotency-Key`) | `location.created`, `location.updated` | 218 DB tests, 14 OpenAPI (31 paths / 38 ops), 15 staging, `ruff`, Playwright E2E | 2026-12-23: `bash scripts/verify-backend.sh` passed. [Spec](../specs/022-service-locations/spec.md), [plan](../specs/022-service-locations/plan.md), and [tasks](../specs/022-service-locations/tasks.md). |
| P3.03 | Define services, price and duration | Locally verified | `apps/catalog` (`Service`, `0003_service`, `require_module_capacity` for `service_catalog`) | Bilingual AR/EN RTL/LTR `WorkspaceServices` | Dual-channel `GET`/`POST /v1/services` (cursor pagination + filters), `GET`/`PATCH /v1/services/{id}` (`ETag`/`If-Match`, optional `Idempotency-Key`, `403 entitlement_required`/`plan_limit_reached`) | `service.created`, `service.updated` | 225 DB tests (incl. PostgreSQL unit-limit concurrency), 14 OpenAPI (33 paths / 42 ops), 15 staging, `ruff`, Playwright E2E | 2026-12-23: `bash scripts/verify-backend.sh` passed. [Spec](../specs/023-catalog-services/spec.md), [plan](../specs/023-catalog-services/plan.md), and [tasks](../specs/023-catalog-services/tasks.md). |
| P3.04 | Assign providers to services and locations | Locally verified | `apps/catalog` (`Provider`, `ProviderAssignment`, `0004_provider_assignments`, I3 cross-tenant 404 checks) | Bilingual AR/EN RTL/LTR `WorkspaceProviders` | Dual-channel `/v1/providers`, `/v1/providers/{id}`, `/v1/provider_assignments`, `DELETE /v1/provider_assignments/{id}` | `provider.created`, `provider.updated`, `provider.assigned`, `provider.unassigned` | 230 DB tests (incl. duplicate assignment concurrency), 14 OpenAPI (37 paths / 49 ops), 15 staging, `ruff`, Playwright E2E | 2026-12-23: `bash scripts/verify-backend.sh` passed. [Spec](../specs/024-provider-assignments/spec.md), [plan](../specs/024-provider-assignments/plan.md), and [tasks](../specs/024-provider-assignments/tasks.md). |
| P3.05 | Manage scoped customer contacts and identity rules | Locally verified | `apps/customers` (`Customer`, `CustomerIdentityPolicy`, `0001_initial`, I7 uniqueness under `lock_workspace`) | Bilingual AR/EN RTL/LTR `WorkspaceCustomers` | Dual-channel `/v1/customer_identity_policy`, `/v1/customers`, `/v1/customers/{id}` (`ETag`/`If-Match`, `Idempotency-Key`) | `customer.created`, `customer.updated` (PII excluded), `customer_policy.updated` | 237 DB tests (incl. I7 email race concurrency), 14 OpenAPI (40 paths / 55 ops), 15 staging, `ruff`, Playwright E2E | 2026-12-23: `bash scripts/verify-backend.sh` passed. [Spec](../specs/025-scoped-customers/spec.md), [plan](../specs/025-scoped-customers/plan.md), and [tasks](../specs/025-scoped-customers/tasks.md). |
| P3.06 | Save, resume and confirm onboarding with eligible modules | Locally verified | `apps/workspaces` (`WorkspaceOnboarding`, `0004_workspace_onboarding`, atomic entitlement grant on confirm) | Bilingual AR/EN RTL/LTR `WorkspaceOnboarding` | Session+CSRF+`Modora-Workspace` `GET`/`PATCH /v1/onboarding`, `POST /v1/onboarding/confirm` (`ETag`/`If-Match`, `Idempotency-Key`, `409 invalid_state_transition`) | `onboarding.confirmed` | 244 DB tests (incl. concurrent confirm `[200, 409]`), 14 OpenAPI (42 paths / 58 ops), 15 staging, `ruff`, Playwright E2E | 2026-12-23: `bash scripts/verify-backend.sh` passed. [Spec](../specs/026-workspace-onboarding/spec.md), [plan](../specs/026-workspace-onboarding/plan.md), and [tasks](../specs/026-workspace-onboarding/tasks.md). |
| P3.07 | Preview, publish and unpublish a public profile | Locally verified | `apps/catalog` (`PublishingService`, `professional_profile` entitlement gate, IP-limited public offering) | Bilingual AR/EN RTL/LTR preview, publish/unpublish & `/p/:slug` | Dual-channel `/v1/profile/preview`, `POST /v1/profile/publish`, `POST /v1/profile/unpublish`, unauthenticated `GET /v1/public/profiles/{slug}` | `profile.published`, `profile.unpublished` | 248 DB tests (incl. P3 Exit Check & concurrent publish `[200, 409]`), 14 OpenAPI (46 paths / 62 ops), 15 staging, `ruff`, Playwright E2E | 2026-12-23: `bash scripts/verify-backend.sh` passed. [Spec](../specs/027-public-profile-publishing/spec.md), [plan](../specs/027-public-profile-publishing/plan.md), and [tasks](../specs/027-public-profile-publishing/tasks.md). |

### P4 — Appointment scheduling

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P4.01 | Set weekly provider hours | Locally verified | `apps/catalog` weekly schedules and explicit `appointment_booking` entitlement | Bilingual AR/EN RTL/LTR weekly-hours editor | Session and credential `GET`/`PATCH /v1/schedules/{provider_id}/{location_id}` with `ETag` and `If-Match` | `schedule.updated` | 257 PostgreSQL tests, 14 OpenAPI tests, 15 staging contract tests, 98 browser regression tests, live bilingual staging | 2026-12-23. Live staging saved, reloaded and closed split hours in English and Arabic. [Spec](../specs/028-provider-weekly-hours/spec.md), [plan](../specs/028-provider-weekly-hours/plan.md), and [tasks](../specs/028-provider-weekly-hours/tasks.md). |
| P4.02 | Apply breaks, holidays and exceptions | Locally verified | Catalog recurring breaks and versioned location/provider date rules | Bilingual AR/EN rules editor and effective-hours preview | Session and credential `GET`/`PATCH` for recurring breaks and dated rules | `schedule.updated`, `schedule_exception.created`, `schedule_exception.updated` | 265 PostgreSQL tests, 14 OpenAPI tests, 15 staging contract tests, 99 browser regression tests, live staging | 2026-12-23. Live browser verified split breaks, custom hours, location closure precedence, and reset. [Spec](../specs/029-schedule-exceptions/spec.md), [plan](../specs/029-schedule-exceptions/plan.md), and [tasks](../specs/029-schedule-exceptions/tasks.md). |
| P4.03 | Configure buffers and booking policies | Locally verified | Booking-owned workspace defaults, per-service overrides, UTC deadline and cutoff rules | Bilingual AR/EN policy and service buffer editor | Session and scoped credential `GET`/`PATCH /v1/booking_policy` and `/v1/appointment_buffers/{service_id}` | `booking_policy.updated`, `appointment_buffer.updated` | 272 PostgreSQL tests, 14 OpenAPI tests, 15 staging contract tests, 100 browser regression tests, live staging | 2026-12-24. Real dashboard round trip verified deadline, cutoff, override persistence and inheritance. [Spec](../specs/030-appointment-policies/spec.md), [plan](../specs/030-appointment-policies/plan.md), and [tasks](../specs/030-appointment-policies/tasks.md). |
| P4.04 | Query availability in the location time zone | Locally verified | Bounded Catalog offering and schedule reads, Booking slot calculation and indexed appointment occupancy | Bilingual availability lookup with offset-bearing local times | Scoped session and credential `GET /v1/appointment_offerings` and `GET /v1/appointment_availability` | — | 285 PostgreSQL tests, 14 OpenAPI tests, 15 staging contract tests, 102 browser regression tests, live staging | 2026-12-24. Verified DST gaps and folds, cross-location conflicts, holiday precedence, live expiry, tenant scope and the browser's location-zone result. [Spec](../specs/031-location-availability/spec.md), [plan](../specs/031-location-availability/plan.md), and [tasks](../specs/031-location-availability/tasks.md). |
| P4.05 | Reserve an exclusive appointment atomically | Locally verified | Booking reservation under the workspace lock with durable caller-scoped idempotency | Availability dashboard reflects committed reservations. Appointment entry form is P4.06. | Scoped session and credential `POST /v1/appointments` and `GET /v1/appointments/{id}` | `appointment.created` | 295 PostgreSQL tests, 14 OpenAPI tests, 15 staging contract tests, 102 browser regression tests, live staging | 2026-12-24. Verified one winner for a browser/credential race, rollback, key replay, revoked replay denial, and live slot removal. [Spec](../specs/032-atomic-appointment-reservation/spec.md), [plan](../specs/032-atomic-appointment-reservation/plan.md), and [tasks](../specs/032-atomic-appointment-reservation/tasks.md). |
| P4.06 | Record an appointment from the dashboard | Locally verified | P4.05 reservation and the scoped Customers collection | Bilingual slot selection, paginated active customers, retry and conflict recovery | Real session API with CSRF and an idempotency key | `appointment.created` | 295 PostgreSQL tests, 14 OpenAPI tests, 15 staging contract tests, 105 browser regression tests, live staging | Live dashboard creation and an API race produced one winner and one conflict. The API detail matched the winning response and the slot disappeared. Independent defensive review cleared after fixing concealed access loss. [Spec](../specs/033-dashboard-appointment-entry/spec.md), [plan](../specs/033-dashboard-appointment-entry/plan.md), and [tasks](../specs/033-dashboard-appointment-entry/tasks.md). |
| P4.07 | Accept public bookings under the selected identity policy | Implemented | Public booking workflow (`apps/booking`, `apps/customers`, `apps/catalog`, `apps/identity`), guest proof digest, strict approval deadline, caller-scoped idempotency (`0005_public_booking`, `0011_public_booking_idempotency`, `0002_customer_booking_account`) | Bilingual AR/EN RTL/LTR `PublicAppointmentBooking` & safe `/sign-in?next=` return | Unauthenticated + verified-session `GET`/`POST /v1/public/profiles/{slug}/appointment_booking`, `appointment_availability`, `appointments` with CSRF, `no-store`, Redis limits | `appointment.created` (`actor.type=public`) | 30 OpenAPI/staging contract tests, `ruff`, `gitleaks`, 5 P4.07 Playwright E2E tests pass; `apps/booking/tests/test_public_booking.py` and live staging await Docker Desktop | 2026-12-25. Independent defensive review cleared. Docker-backed PostgreSQL/Redis/staging verification pending Docker daemon startup. [Spec](../specs/034-public-appointment-booking/spec.md), [plan](../specs/034-public-appointment-booking/plan.md), and [tasks](../specs/034-public-appointment-booking/tasks.md). |
| P4.08 | Confirm or decline eligible requests | Implemented | Pure domain decision rules (`apps/booking/domain/decisions.py`), `DecisionService`, listing index (`0006_appointment_listing_index`), shared `appointment.decision` idempotency | Bilingual AR/EN RTL/LTR `WorkspaceAppointmentRequests` with retry & `409` recovery | Dual-channel `GET /v1/appointments`, `POST /v1/appointments/{id}/confirm`, `POST /v1/appointments/{id}/decline` | `appointment.confirmed`, `appointment.declined` | OpenAPI/staging contracts, `ruff`, Playwright E2E pass; `apps/booking/tests/test_decisions.py` awaits Docker Desktop | 2026-12-25. Independent defensive review cleared. Docker-backed PostgreSQL/Redis/staging verification pending Docker daemon startup. [Spec](../specs/035-appointment-decisions/spec.md), [plan](../specs/035-appointment-decisions/plan.md), and [tasks](../specs/035-appointment-decisions/tasks.md). |
| P4.09 | Reschedule without losing the original slot on failure | Implemented | Pure rescheduling rules (`apps/booking/domain/rescheduling.py`), self-excluding occupancy check, `RescheduleService` & `PublicRescheduleService`, cutoff & proof-before-idempotency | Bilingual AR/EN RTL/LTR `WorkspaceAppointmentReschedule` & `PublicAppointmentReschedule` | Dual-channel `POST /v1/appointments/{id}/reschedule` and public `POST /v1/public/profiles/{slug}/appointments/{id}/reschedule` | `appointment.rescheduled` | OpenAPI/staging contracts, `ruff`, Playwright E2E pass; `apps/booking/tests/test_rescheduling.py` awaits Docker Desktop | 2026-12-25. Independent defensive review cleared. Docker-backed PostgreSQL/Redis/staging verification pending Docker daemon startup. [Spec](../specs/036-appointment-rescheduling/spec.md), [plan](../specs/036-appointment-rescheduling/plan.md), and [tasks](../specs/036-appointment-rescheduling/tasks.md). |
| P4.10 | Cancel and release availability once | Implemented | Pure cancellation rules (`apps/booking/domain/cancellations.py`), `CancellationService` & `PublicCancellationService`, one-time release & cutoff/proof guards | Bilingual AR/EN RTL/LTR dashboard & public cancel controls with retry & `409` recovery | Dual-channel `POST /v1/appointments/{id}/cancel` and public `POST /v1/public/profiles/{slug}/appointments/{id}/cancel` | `appointment.cancelled` | OpenAPI/staging contracts, `ruff`, Playwright E2E pass; `apps/booking/tests/test_cancellations.py` awaits Docker Desktop | 2026-12-25. Independent defensive review cleared. Docker-backed PostgreSQL/Redis/staging verification pending Docker daemon startup. [Spec](../specs/037-appointment-cancellations/spec.md), [plan](../specs/037-appointment-cancellations/plan.md), and [tasks](../specs/037-appointment-cancellations/tasks.md). |
| P4.11 | Record attendance, completion and no-show | Implemented | Pure outcome transition rules (`apps/booking/domain/outcomes.py`, `no_show` requires `now >= starts_at`), `OutcomeService`, shared `appointment.outcome` idempotency | Bilingual AR/EN RTL/LTR operator Check in / Complete / No-show controls in `WorkspaceAppointmentCalendar` | Dual-channel `POST /v1/appointments/{id}/check_in`, `complete`, `no_show` | `appointment.checked_in`, `appointment.completed`, `appointment.no_show` | OpenAPI/staging contracts, `ruff`, Playwright E2E pass; `apps/booking/tests/test_outcomes.py` awaits Docker Desktop | 2026-12-25. Independent defensive review cleared. Docker-backed PostgreSQL/Redis/staging verification pending Docker daemon startup. [Spec](../specs/038-appointment-outcomes/spec.md), [plan](../specs/038-appointment-outcomes/plan.md), and [tasks](../specs/038-appointment-outcomes/tasks.md). |
| P4.12 | View calendar and booking history | Implemented | Pure 31-day range & local-time rules (`apps/booking/domain/calendar.py`), `CalendarService` with `.select_related(...)` & `(starts_at, id)` keyset pagination (`0007_appointment_calendar_indexes`) | Bilingual AR/EN RTL/LTR `WorkspaceAppointmentCalendar` with range, status filter & pagination | Dual-channel `GET /v1/appointment_calendar` & extended filtered `GET /v1/appointments` | — | OpenAPI/staging contracts, `ruff`, Playwright E2E pass; `apps/booking/tests/test_calendar.py` (incl. O(1) query-count N+1 guard) awaits Docker Desktop | 2026-12-25. Independent defensive review cleared. Docker-backed PostgreSQL/Redis/staging verification pending Docker daemon startup. [Spec](../specs/039-appointment-calendar/spec.md), [plan](../specs/039-appointment-calendar/plan.md), and [tasks](../specs/039-appointment-calendar/tasks.md). |
| P4.13 | Send authorized transactional confirmations | Implemented | Pure bilingual AR/EN templates & backoff (`apps/booking/domain/notifications.py`), `AppointmentNotification` (`0008_appointment_notifications`), two-phase lock-free Celery/SMTP delivery & 30s sweep | Bilingual AR/EN RTL/LTR privacy-safe `WorkspaceAppointmentNotifications` history viewer | Dual-channel `GET /v1/appointments/{id}/notifications` (69 OpenAPI paths / 91 ops total) | Outbound transactional email (lock-free SMTP) | 30 OpenAPI/staging contract tests, `ruff`, 122 Playwright E2E tests pass; `apps/booking/tests/test_notifications.py` awaits Docker Desktop | 2026-12-25. Independent defensive review cleared. Docker-backed PostgreSQL/Redis/staging verification pending Docker daemon startup. [Spec](../specs/040-appointment-notifications/spec.md), [plan](../specs/040-appointment-notifications/plan.md), and [tasks](../specs/040-appointment-notifications/tasks.md). |

### P5 — First production release

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P5.01 | Show daily bookings and next actions | Implemented | `apps/booking` | `WorkspaceDailySummary` | `GET /v1/appointments/daily_summary` | — | Unit + Playwright mock | Pending Docker Desktop for live DB/Redis |
| P5.02 | Manage plan access and enforce usage limits | Implemented | `apps/workspaces` | `WorkspacePlanAccess` | `GET/PATCH /v1/workspace_plan_access` | — | Unit + Playwright mock | Pending Docker Desktop for live DB/Redis |
| P5.03 | Operate support and administration with audited access | Implemented | `apps/workspaces` | `WorkspaceSupportAccess` | `GET /v1/workspace_audit_entries`, `POST /v1/workspace_support_access/inspect` | — | Unit + Playwright mock | Pending Docker Desktop for live DB/Redis |
| P5.04 | Publish bilingual landing page, availability labels and opt-in waitlist | Implemented | `apps/workspaces` | `LandingPage` | `GET /v1/public/offerings`, `POST /v1/public/waitlist` | — | Unit + Playwright mock | Pending Docker Desktop for live DB/Redis |
| P5.05 | Measure onboarding and first completed booking | Implemented | `apps/booking` | — | `GET /v1/workspace_metrics` | — | Domain + API unit | Zero-PII aggregate metrics; pending Docker Desktop for live DB |
| P5.06 | Exercise alerts, backups, restore and rollback | Implemented | `scripts/ops/` | — | — | — | `tests/test_ops_scripts.py` | Runbook in `docs/operations.md`; live drill pending Docker Desktop |
| P5.07 | Run the solo appointment scenario through UI and external client | Locally verified | Disposable Compose with PostgreSQL, Redis, Celery and Mailpit | Registration, onboarding, publication, AR/EN guest requests, operator decisions and completion | Bearer appointment, daily summary and funnel reconciliation | Eight signed lifecycle events and one idempotent redelivery | `python3 scripts/verify-registration-local.py --solo-appointment` | 2026-12-26 UTC. [Continuous acceptance results](p4-p8-verification-report.md#p507-solo-appointment-acceptance) |
| P5.08 | Deploy an authorized release and verify production health | Planned | — | — | — | — | `verify_release_readiness.py` | `specs/048-production-release-health/`; pending explicit operator authorization |

> **P5 evidence note (live Docker Compose PostgreSQL + Redis):**
> - `bash scripts/verify-backend.sh`: `build`, `services`, `database-readiness`, `ruff-check`, `ruff-format`, `staging-contract-tests` (16/16), `openapi-contract-tests` (14/14, 76 paths / 99 ops), `model-drift` (`0006_waitlist_and_support_audit.py`), `migrate`, and `migration-check` all **PASS**.
> - `database-tests`: **337 passed** (all P5 backend tests passed against real PostgreSQL after fixing `test_missing_workspace_header_rejected` same-origin header). There are 22 pre-existing P4 errors unrelated to P5 (`test_calendar`, `test_cancellations`, `test_decisions`, `test_notifications`, `test_outcomes`, `test_rescheduling` missing `make_credential` helper in P4 test fixtures).
> - Frontend: `typecheck`, `build`, and all **9/9** P5 Playwright E2E tests **PASS**.
> - Security & ops: `gitleaks` 0 leaks; `scripts/ops/verify_release_readiness.py` `ok: true`; `shellcheck scripts/ops/*.sh` PASS; `pytest tests/test_ops_scripts.py` 6/6 PASS.
> - P5.08 remains `Planned` / **Pending explicit operator authorization** for production deployment.

### P6 — Teams and locations

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P6.01 | Invite and revoke staff | Locally verified | `apps/workspaces` (`StaffInvitation`, `Membership.revoked_at`, `0007_staff_invitations_and_audit`, `0012_membership_credential_scopes`), owner-protected anti-spoofing RBAC (`receptionist`/`provider`), SHA-256 + ephemeral Fernet token wipe, lock-free two-phase Celery/SMTP delivery & 30s sweep | Bilingual AR/EN RTL/LTR `WorkspaceTeam`, `/accept-invitation` (fragment-stripped safe auth return), and staff accessible-workspace switching | Dual-channel `/v1/memberships`, `/v1/memberships/{id}`, `/v1/memberships/{id}/revoke`, `/v1/staff_invitations`, `/v1/staff_invitations/{id}/revoke`, session-only `/v1/workspaces/accessible` & `/v1/staff_invitations/accept` (83 OpenAPI paths / 107 ops) | `membership.invited`, `membership.invitation_revoked`, `membership.accepted`, `membership.revoked` (PII-free outbox + transactional audit) | 380 PostgreSQL tests (incl. revocation-during-use concurrency), 14 OpenAPI, 16 staging, `ruff`, `gitleaks`, 135 Playwright E2E (0 failed) | 2026-12-26: Independent DDD, security/RBAC, contract, and full-suite regression verification passed (`bash scripts/verify-backend.sh`, `npm run format:check && lint && typecheck && build && test:e2e`, `gitleaks`). [Spec](../specs/049-staff-invitations-revocation/spec.md), [plan](../specs/049-staff-invitations-revocation/plan.md), and [tasks](../specs/049-staff-invitations-revocation/tasks.md). |
| P6.02 | Scope roles by branch and department | Locally verified | `apps/workspaces` (`Branch`, `Department`, nullable scope FKs on `Membership`/`StaffInvitation`, `0008_branches_departments_and_scopes`, `0013_branch_credential_scopes`), strict-DDD UUID link on `catalog.Location` (`0007_location_branch_department`), fail-closed `ActorScope` & `resolve_membership_scope` enforced across branches/departments/locations/schedules/exceptions/offerings/availability/appointments/calendar/daily-summary/notifications | Bilingual AR/EN RTL/LTR `WorkspaceOrganization`, scoped invite & active-member scope edit dialog in `WorkspaceTeam`, location branch/department selectors in `WorkspaceLocations`, and scope badges on `AccountPage`/`WorkspacePage` | Dual-channel `/v1/branches`, `/v1/branches/{id}`, `/v1/branches/{id}/archive`, `/v1/departments`, `/v1/departments/{id}`, `/v1/departments/{id}/archive`, `PATCH /v1/memberships/{id}`, plus optional `branch_id`/`department_id` on invites, memberships, accessible workspaces & locations (89 OpenAPI paths / 118 ops) | `branch.created`, `branch.updated`, `branch.archived`, `department.created`, `department.updated`, `department.archived`, `membership.scope_updated` (PII-free outbox + transactional audit) | 390 PostgreSQL tests (incl. branch/dept & scope-change concurrency), 14 OpenAPI, 16 staging, `ruff`, `gitleaks`, 138 Playwright E2E (0 failed) | 2026-12-26: Independent DDD, security/RBAC/scope, contract, and full-suite regression verification passed (`bash scripts/verify-backend.sh`, `npm run format:check && lint && typecheck && build && test:e2e`, `gitleaks`). [Spec](../specs/050-branch-department-scoping/spec.md), [plan](../specs/050-branch-department-scoping/plan.md), and [tasks](../specs/050-branch-department-scoping/tasks.md). |
| P6.03 | Coordinate schedules across authorized locations | Locally verified | `apps/catalog` (`Provider.linked_account_id`, `0008_provider_linked_account`, leaf `pg_advisory_xact_lock` via `bootstrap.py`), `apps/booking` (`coordination.py`, `0009_appointment_provider_occupancy_index`, shared-provider cross-tenant occupancy & conflict prevention) | Bilingual AR/EN RTL/LTR `WorkspaceScheduleCoordination` mounted in `WorkspacePage` for owners & active staff (multi-TZ hours, conflict badges, opaque busy blocks, authority-loss concealment) | Dual-channel `GET /v1/schedule_coordination` (`appointments:read` + `appointment_booking` entitlement, bounded 1–7 days, `ActorScope` `404` isolation, 3-key opaque busy intervals; 90 OpenAPI paths / 119 ops) | Read endpoint emits zero events; cross-tenant conflicts roll back with zero events/notifications | 399 PostgreSQL tests (incl. `test_p6_exit_check.py` proving all 3 P6 Exit Check invariants), 14 OpenAPI, 16 staging, `ruff`, `gitleaks`, 140 Playwright E2E (0 failed) | 2026-12-26: Independent DDD, security/privacy, concurrency, contract, and full-suite regression verification passed (`bash scripts/verify-backend.sh`, `npm run format:check && lint && typecheck && build && test:e2e`, `gitleaks`). **P6 Exit Check passed**: receptionist revocation during use denies access & future scoped deliveries, branch/department roles see only authorized locations with opaque busy blocks, and shared-provider cross-tenant conflicts produce 1 winner + 1 generic `409` with zero other-tenant leakage. [Spec](../specs/051-multi-location-schedule-coordination/spec.md), [plan](../specs/051-multi-location-schedule-coordination/plan.md), and [tasks](../specs/051-multi-location-schedule-coordination/tasks.md). |

### P7 — Exclusive resources

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P7.01 | Register bookable resources | Locally verified | `apps/catalog` (`BookableResource`, `0009_bookable_resource`, `domain/resources.py`, `application/resources.py` with `get_active_resources_for_booking` DTO selector), `apps/workspaces` (`resource_management` entitlement + `grant_resource_management` command + `resources:read`/`write` RBAC + 5 `resource.*` audit actions, `0009_resource_management_entitlement_and_audit`), fail-closed `ActorScope` & lock-time credential recheck | Bilingual AR/EN RTL/LTR `WorkspaceResources` mounted in `WorkspacePage` for owners (`canWrite`) and staff (read-only), entitlement-disabled notice, filters, cursor pagination, `<dialog>` archive confirmation | Dual-channel `/v1/resources`, `/v1/resources/{id}`, `/v1/resources/{id}/{activate,deactivate,archive}` (`catalog:read`/`catalog:write`, `ETag`/`If-Match`, optional `Idempotency-Key`; 95 OpenAPI paths / 126 ops) | `resource.created`, `resource.updated`, `resource.activated`, `resource.deactivated`, `resource.archived` (PII-free outbox + transactional audit) | 22 PostgreSQL 17 + Redis tests (incl. duplicate code, `deactivate` vs `archive`, and credential revocation concurrency), 37 contract/policy tests (14 OpenAPI, 16 staging), `ruff`, `gitleaks`, 144 Playwright E2E (0 failed) | 2026-12-26: Independent DDD, security/RBAC/entitlement, concurrency, contract, and frontend E2E verification passed (`ruff`, `gitleaks`, `makemigrations --check`, PostgreSQL 17 + Redis `manage.py test`, `npm run format:check && lint && typecheck && build && test:e2e`). Note: Docker daemon unavailable locally; verified directly against Postgres.app 17 + Redis. [Spec](../specs/052-bookable-resources/spec.md), [plan](../specs/052-bookable-resources/plan.md), and [tasks](../specs/052-bookable-resources/tasks.md). |
| P7.02 | Reserve rooms, courts or equipment with required providers | Locally verified | `apps/booking` (`AppointmentResource` strict-DDD `UUIDField` join + `Appointment` occupancy index, `0010_appointment_resources`, stdlib-only `domain/resources.py` with coalesced `merge_occupied_intervals`, resource-aware availability/reservations/rescheduling/cancellations/calendar/decisions/outcomes), `apps/catalog` (batched `get_resources_by_ids` DTO selector), dual `appointment_booking` + `resource_management` gating & fail-closed `ActorScope` | Bilingual AR/EN RTL/LTR optional resource checklist in `WorkspaceAppointmentAvailability` & `WorkspaceAppointmentBooking`, `409` resource conflict recovery, resource-aware `WorkspaceAppointmentReschedule`, and resource badges + `resource_id` filter in `WorkspaceAppointmentCalendar` | Dual-channel additive `resource_ids`/`resource_id`/`resources` on `/v1/appointment_availability`, `/v1/appointments`, `/v1/appointments/{id}`, `/v1/appointments/{id}/reschedule`, and `/v1/appointment_calendar` (95 OpenAPI paths / 126 ops; O(1) query count preserved) | Additive PII-free `resource_ids` on `appointment.*` events (`previous_resource_ids` + `resource_ids` on `appointment.rescheduled`); conflicting resources roll back with zero events/notifications | 54 PostgreSQL 17 + Redis tests across 11 suites (incl. `test_p7_exit_check.py`, `test_resource_reservations.py`, O(1) calendar N+1 guard), 41 contract/policy tests (14 OpenAPI, 16 staging), `ruff`, `gitleaks`, 147 Playwright E2E (0 failed) | 2026-12-26: Independent DDD, security/RBAC/entitlement, concurrency, contract, and frontend E2E verification passed (`ruff`, `gitleaks`, `makemigrations --check`, PostgreSQL 17 + Redis `manage.py test`, `npm run format:check && lint && typecheck && build && test:e2e`). **P7 Exit Check passed**: conflicting resource prevents and rolls back the entire reservation (`409 booking_conflict`, zero partial rows/events/notifications), concurrent multi-provider shared-resource and resource-deactivation races serialize cleanly, and the end-to-end bilingual Venue workflow passes across Dashboard UI, Bearer API, and signed webhook outbox. [Spec](../specs/053-exclusive-resource-reservations/spec.md), [plan](../specs/053-exclusive-resource-reservations/plan.md), and [tasks](../specs/053-exclusive-resource-reservations/tasks.md). |

### P8 — Capacity reservations

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P8.01 | Define departures or session occurrences | Locally verified | `apps/booking` (`Occurrence`, `0011_capacity_occurrence`, stdlib `domain/occurrences.py`, `OccurrenceService` + `lock_occurrence_for_capacity`), `apps/catalog` (read-only O(1) batched `capacity_offerings.py` DTO selectors), `apps/workspaces` (`capacity_booking` entitlement + `grant_capacity_booking` command + `occurrences:read`/`write` RBAC + 6 `occurrence.*` audit actions, `0010_capacity_booking_entitlement_and_audit`), `apps/integrations` (`capacity:read`/`write` scopes + widened `PositiveIntegerField` `scope_mask`, `0014_capacity_credential_scopes`), fail-closed `ActorScope` & pre-transaction admission | Bilingual AR/EN RTL/LTR `WorkspaceOccurrences` mounted in `WorkspacePage` for owners (`canWrite`) and staff (read-only), IANA location timezone conversion, minimal `PATCH`, `<dialog>` cancel confirmation, entitlement-disabled notice, `capacity:read`/`write` in `WorkspaceCredentials` & `capacity_booking` in `planAccessApi` | Dual-channel `/v1/occurrences`, `/v1/occurrences/{id}`, `/v1/occurrences/{id}/{close,reopen,cancel}` (`capacity:read`/`capacity:write`, `ETag`/`If-Match`, optional `Idempotency-Key`, chronological `(starts_at, id)` cursor pagination & O(1) queries; 100 OpenAPI paths / 133 ops) | `occurrence.created`, `occurrence.updated`, `occurrence.capacity_changed`, `occurrence.closed`, `occurrence.reopened`, `occurrence.cancelled` (PII-free outbox + transactional audit) | 127 PostgreSQL 17 + Redis tests (incl. `test_occurrence_concurrency` duplicate code / `If-Match` / revocation races), 47 contract/policy pytest tests (68 subtests, OpenAPI 100/133, staging), `ruff`, `gitleaks`, 151 Playwright E2E (0 failed) | 2026-12-26: Independent DDD, security/RBAC/entitlement, concurrency, contract, and frontend E2E verification passed (`ruff`, `gitleaks`, `makemigrations --check`, Postgres.app 17 + ephemeral Redis `manage.py test`, `npm run format:check && lint && typecheck && build && test:e2e`). Note: Docker daemon unavailable locally; verified directly against Postgres.app 17 + ephemeral Redis. [Spec](../specs/054-capacity-occurrences/spec.md), [plan](../specs/054-capacity-occurrences/plan.md), and [tasks](../specs/054-capacity-occurrences/tasks.md). |
| P8.02 | Reserve quantities with expiring holds | Locally verified | `apps/booking` (`CapacityBooking`, `0012_capacity_booking`, stdlib `domain/capacity_bookings.py`, `CapacityBookingService` with atomic `Occurrence` row lock + conditional `reserved_quantity <= total_capacity - qty` update & TTL clamping `<= occurrence.starts_at`), `apps/customers` (read-only O(1) batched `capacity_customers.py` DTO selectors), `apps/workspaces` (`capacity_bookings:read`/`write` `_STAFF_OPERATIONAL` RBAC + `capacity_booking.held` audit, `0011_capacity_booking_audit`), pre-transaction `_admit_write` & lock-time authority recheck before idempotency replay | Bilingual AR/EN RTL/LTR `WorkspaceCapacityHolds` mounted in `WorkspacePage` for owners and active staff, live `modora-capacity-updated` sync to `WorkspaceOccurrences`, per-attempt `Idempotency-Key` preserved across `429`/`503` retries & reset on edits, `409 capacity_exhausted` / `invalid_state_transition` recovery, 320px RTL mobile zero overflow | Dual-channel `GET`/`POST /v1/capacity_bookings` (mandatory `Idempotency-Key`), `GET /v1/capacity_bookings/{id}` (`capacity:read`/`capacity:write`, `ETag`, O(1) batched queries, fail-closed `ActorScope`; 102 OpenAPI paths / 136 ops) | `capacity_booking.held` (PII-free outbox + transactional audit) | 123 PostgreSQL 17 + Redis `apps.booking.tests` (incl. `test_capacity_hold_concurrency` 4-thread oversell prevention on 5 seats, 3-thread same-key retry, revocation blocking replay, O(1) query guard), 47 contract/policy pytest tests (72 subtests, OpenAPI 102/136, staging), `ruff`, `gitleaks`, 155 Playwright E2E (0 failed) | 2026-12-26: Independent DDD, security/RBAC/entitlement, concurrency, contract, and frontend E2E verification passed with 0 defects (`ruff`, `gitleaks`, `makemigrations --check`, Postgres.app 17 + ephemeral Redis `manage.py test`, `npm run format:check && lint && typecheck && build && test:e2e`). Note: Docker daemon unavailable locally; verified directly against Postgres.app 17 + ephemeral Redis. [Spec](../specs/055-capacity-holds/spec.md), [plan](../specs/055-capacity-holds/plan.md), and [tasks](../specs/055-capacity-holds/tasks.md). |
| P8.03 | Confirm, expire or release seats atomically | Locally verified | `apps/booking` (zero schema churn; zero-cycle `application/capacity_expiry.py` with `expire_due_holds_for_occurrence` lazy expiry & bounded `CapacityHoldExpiryService.sweep`, Celery task `booking.sweep_expired_capacity_holds` scheduled every `30.0`s in `modora/settings.py`, atomic `confirm` & `cancel` with global deadlock-free `Workspace -> ... -> Occurrence -> CapacityBooking` lock order & mutually exclusive `hold_expires_at > now` vs `<= now` guards), `apps/workspaces` (`capacity_booking.{confirmed,cancelled,expired}` audit actions, `0012_capacity_booking_lifecycle_audit`) | Bilingual AR/EN RTL/LTR `Confirm`, `Release hold`, and native `<dialog>` `Cancel booking` controls in `WorkspaceCapacityHolds`, lifecycle timestamps, `If-Match` + `Idempotency-Key`, live `modora-capacity-updated` seat restoration in `WorkspaceOccurrences`, `409`/`412` recovery, and full EN/AR Training Session E2E | Dual-channel `POST /v1/capacity_bookings/{id}/confirm` and `POST /v1/capacity_bookings/{id}/cancel` (`capacity:write`, optional `If-Match` & `Idempotency-Key`, single pre-transaction write rate-limit admission; 104 OpenAPI paths / 138 ops) | `capacity_booking.confirmed`, `capacity_booking.cancelled`, `capacity_booking.expired` (`actor_type="system"`, nil UUID `SYSTEM_ACTOR_ID`, `request_id=None` on expiry; PII-free outbox + transactional audit) | 130 PostgreSQL 17 + Redis `apps.booking.tests` (incl. `test_capacity_hold_lifecycle_concurrency` double-cancel / confirm-vs-sweep / confirm-vs-cancel / revocation races & `test_p8_exit_check.py`), 48 contract/policy pytest tests (78 subtests, OpenAPI 104/138, staging), `ruff`, `gitleaks`, 156 Playwright E2E (0 failed) | 2026-12-27: Independent DDD, security/RBAC/entitlement, concurrency, contract, and frontend E2E verification passed (`ruff`, `gitleaks`, `makemigrations --check`, Postgres.app 17 + ephemeral Redis `manage.py test`, `npm run format:check && lint && typecheck && build && test:e2e`). Note: Docker daemon unavailable locally; verified directly against Postgres.app 17 + ephemeral Redis. **P8 Exit Check passed**: 5-contender concurrent requests cannot oversell the final seats (`409 capacity_exhausted`), confirm-vs-expire and double-cancel races serialize cleanly without deadlocks or double-release, expired holds release seats via both lazy expiry and 30s Celery Beat sweep, and the end-to-end bilingual Event / Training Session workflow passes across Dashboard UI, Bearer API, signed webhook outbox, and audit log. [Spec](../specs/056-capacity-hold-lifecycle/spec.md), [plan](../specs/056-capacity-hold-lifecycle/plan.md), and [tasks](../specs/056-capacity-hold-lifecycle/tasks.md). |

### P9 — Sales workflows

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P9.01 | Capture leads | Implemented | `apps/crm` Lead aggregate, CRM entitlement, scoped assignment, transactional outbox/audit and caller-scoped idempotency | Bilingual `WorkspaceLeads` capture, browse, detail/edit, scoped assignment and filters; stale access data is cleared | Session/Bearer `GET`/`POST /v1/leads`, `GET`/`PATCH /v1/leads/{id}`, `GET /v1/lead_assignees` | `lead.created`, `lead.updated` | 488 Django tests, 17 staging/OpenAPI contracts, 7 plan-access tests, 10/10 lead E2E and 166/173 full frontend E2E; private local live staging passed | Independent Sol review approved. [Spec](../specs/057-lead-capture/spec.md), [plan](../specs/057-lead-capture/plan.md), [tasks](../specs/057-lead-capture/tasks.md), [contract](../specs/057-lead-capture/contracts/leads.md), [verification](../specs/057-lead-capture/verification.md). |
| P9.02 | Move deals through a pipeline | Implemented | `apps/crm` Deal aggregate, one-deal-per-lead conversion, revisioned workspace pipeline, tenant/scope authorization, idempotency, transactional activity/audit/outbox | Bilingual `WorkspaceDeals` conversion, filtered board, detail/history, stage movement, owner pipeline editor; RTL/LTR and 320px/1280px verified | Session/Bearer `POST /v1/leads/{id}/deal`, `GET /v1/deals`, `GET /v1/deals/{id}`, `PATCH /v1/deals/{id}/stage`, `GET /v1/deals/{id}/activity`, `GET/PUT /v1/pipeline` | `deal.created`, `deal.stage_changed`, `pipeline.updated` | 555 PostgreSQL-backed Django tests, 17 staging contracts, 18 OpenAPI contracts, 7 plan-access tests, 168 frontend E2E passed / 8 staging-only skips, 8/8 disposable staging browser checks | [Spec](../specs/058-deal-pipeline/spec.md), [plan](../specs/058-deal-pipeline/plan.md), [tasks](../specs/058-deal-pipeline/tasks.md), [verification](../specs/058-deal-pipeline/verification.md); independent Sol review approved. |
| P9.03 | Assign follow-ups | Implemented | `apps/crm` Follow-up aggregate, current scoped assignee validation, UTC due instant and lifecycle, signed actor/filter/scope-bound cursor, idempotent `ETag` updates, atomic DealActivity/audit/outbox; explicit `follow_ups:read/write/complete` credential scopes | Bilingual RTL/LTR Deal detail and cursor-paged work queue with status/deal/assigned-to-me filters, assignee paging, owner/receptionist management, provider read and own-assignment completion; authority-loss concealment; accessible DST offset choices and resolved time | Session/Bearer `GET /v1/follow_ups`, `GET /v1/follow_ups/{id}`, `PATCH /v1/follow_ups/{id}`, `GET /v1/deals/{id}/follow_ups`, `GET /v1/deals/{id}/follow_up_assignees`, `POST /v1/deals/{id}/follow_ups` | `follow_up.created`, `follow_up.updated`, `follow_up.completed`, `follow_up.cancelled`; PII-free transactional events and activity | 570 PostgreSQL-backed Django tests, 17 staging / 19 OpenAPI contract tests, 7 plan-access tests; frontend format/lint/typecheck/build and 174 passed / 9 staging-only skipped E2E; 9/9 disposable staging browser checks | Independent Sol review approved; all disposable resources removed. [Spec](../specs/059-sales-follow-ups/spec.md), [plan](../specs/059-sales-follow-ups/plan.md), [tasks](../specs/059-sales-follow-ups/tasks.md), [verification](../specs/059-sales-follow-ups/verification.md). |

### P10 — Payments and billing

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P10.01 | Initiate provider-neutral checkout | Locally verified | `apps/payments` (`PaymentService`, `PaymentReference`, `PaymentGateway` protocol, `MerchantGatewayConfig` Fernet-encrypted secrets, `PaymentAttempt` immutable amount/currency/provider/merchant, `0001_initial`), `SandboxGatewayAdapter` (`sandbox_verified`, gated by `PAYMENTS_SANDBOX_ENABLED`), honest fail-closed `XCashAdapter` & `EasyCashAdapter` (`supported_capabilities=frozenset()`, `unverified_pending_official_docs`), `payments` entitlement & RBAC (`0016`, `0019` scopes `2^25..2^29`) | Bilingual AR/EN RTL/LTR `WorkspacePayments` (owner gateway config with masked secrets & unverified provider badges, checkout initiation, entitlement gating, authority-loss concealment) | Dual-channel `/v1/payment_gateways`, `/v1/payment_gateways/{id}`, `/v1/payments/checkout`, `/v1/payments/attempts`, `/v1/payments/attempts/{id}` (mandatory `Idempotency-Key`, 132 OpenAPI paths / 174 ops total) | `payment.initiated`, `payment.succeeded`, `payment.failed` (PII-free outbox + transactional audit) | 21 real PostgreSQL `apps.payments.tests` (incl. `TransactionTestCase` lock-free I/O, idempotency, Phase 3 webhook-race guard), 19 OpenAPI, 17 staging, `ruff`, `gitleaks`, 179 Playwright E2E (0 failed) | 2026-12-27: Independent `Gemini Neon (Medium)` review **APPROVED**. Live XCash & Easy Cash HTTP integration remains blocked on official provider API docs by policy. [Spec](../specs/060-provider-neutral-checkout/spec.md), [plan](../specs/060-provider-neutral-checkout/plan.md), and [tasks](../specs/060-provider-neutral-checkout/tasks.md). |
| P10.02 | Verify provider callbacks and reconcile unknown outcomes | Locally verified | `apps/payments` (`PaymentWebhookEvent` durable dedup `(provider, merchant_ref, event_id)`, constant-time HMAC-SHA256 compare, merchant/ref/amount/currency/transition verification, `late_payment_review_required` flagging without un-voiding, `payments.reconcile_unknown_payments` 60s Celery Beat sweep) | Bilingual AR/EN RTL/LTR attempt status badges, explicit Reconcile action, and `late_payment_review_required` warning banner + `resolve_reconciliation` in `WorkspacePayments` | Public `POST /v1/payment_webhooks/{provider}/{config_id}` (excluded from `session_transport` allowlist) + dual-channel `/v1/payments/attempts/{id}/reconcile` & `/resolve_reconciliation` | `payment.succeeded`, `payment.failed` fired independently of inbound callbacks; `payment.reconciled` / `payment.late_flagged` audit | Covered by 21 PostgreSQL `apps.payments.tests` (forged sig, wrong amount/currency, duplicate/out-of-order callbacks, late payment on voided record, P10 Exit Check) + Playwright E2E | 2026-12-27: Independent `Gemini Neon (Medium)` review **APPROVED**. **P10 Exit Check passed**: duplicate callbacks cannot double-charge or un-void expired/voided billing records, and outbound events fire independently. [Spec](../specs/061-payment-callbacks-reconciliation/spec.md), [plan](../specs/061-payment-callbacks-reconciliation/plan.md), and [tasks](../specs/061-payment-callbacks-reconciliation/tasks.md). |
| P10.03 | Handle refunds | Locally verified | `apps/payments` (`Refund` separate aggregate bound to original gateway/merchant, lock order `Workspace -> BillingRecord -> PaymentAttempt -> Refund`, cumulative refund cap incl. `pending`/`unknown`, 3-phase lock-free refund with `GatewayRejectedError`/unexpected error handling & `lock_workspace` Phase 3, `payments:refund` owner-only RBAC) | Bilingual AR/EN RTL/LTR owner-only partial/full refund `<dialog>` with exact integer remaining refundable balance, `unknown` status handling, `Idempotency-Key`, and refunds list in `WorkspacePayments` | Dual-channel `/v1/payments/attempts/{id}/refunds`, `/v1/payments/refunds`, `/v1/payments/refunds/{id}` | `payment.refunded` (PII-free outbox + transactional audit) | Covered by 21 PostgreSQL `apps.payments.tests` (concurrent over-refund race, mid-call revocation, adapter rejection/unexpected error) + Playwright E2E | 2026-12-27: Independent `Gemini Neon (Medium)` review **APPROVED**. [Spec](../specs/062-payment-refunds/spec.md), [plan](../specs/062-payment-refunds/plan.md), and [tasks](../specs/062-payment-refunds/tasks.md). |
| P10.04 | Issue billing records | Locally verified | `apps/billing` (`BillingSequence`, `BillingRecord`, `BillingLineItem`, `0001_initial`, pure stdlib integer minor-unit/`Decimal` math, zero `apps.payments` imports, `draft -> issued -> partially_paid -> paid | void`, credit notes, cross-module `application/settlement.py` returning `late_payment=True` on void/overpaid records, `billing` entitlement & RBAC) | Bilingual AR/EN RTL/LTR `WorkspaceBilling` (filters, cursor pagination, draft/credit-note builder with live integer math, printable invoice view, empty-body `issue`/`void` `<dialog>`, checkout handoff, entitlement gating) | Dual-channel `/v1/billing_records`, `/v1/billing_records/{id}`, `/v1/billing_records/{id}/issue`, `/v1/billing_records/{id}/void` (`ETag`/`If-Match`, `Idempotency-Key`) | `billing_record.issued`, `billing_record.voided` (PII-free outbox + transactional audit) | 16 real PostgreSQL `apps.billing.tests` (unit, API, RBAC/isolation, sequential numbering & settlement concurrency races) + 570 Docker DB tests + 179 Playwright E2E | 2026-12-27: Independent `Gemini Neon (Medium)` review **APPROVED**. [Spec](../specs/063-billing-records/spec.md), [plan](../specs/063-billing-records/plan.md), and [tasks](../specs/063-billing-records/tasks.md). |

### P11 — Menus and orders

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P11.01 | Publish menu items and availability | Locally verified | `apps/orders` (`MenuItem`, `0001_initial`, pure stdlib `domain/menu_validation.py`, `orders` entitlement & `menu:{read,write}` RBAC via `workspaces/0017`, `PositiveBigIntegerField` `scope_mask` `2^30..2^33` via `integrations/0020`, fail-closed `ActorScope`) | Bilingual AR/EN RTL/LTR `WorkspaceMenu` (owner CRUD, category/display_order, integer minor-unit pricing, publish/unpublish/archive `<dialog>`, availability toggle, `ETag`/`If-Match`, entitlement gating, authority-loss concealment) + `PublicMenuOrder` (hides silently on error/404) | Dual-channel `/v1/menu_items`, `/v1/menu_items/{id}`, `/v1/menu_items/{id}/{publish,unpublish,archive}` (empty POST) + unauthenticated `GET /v1/public/profiles/{slug}/menu` (147 OpenAPI paths / 192 ops total) | `menu.item_created`, `menu.item_updated`, `menu.item_published`, `menu.item_unpublished`, `menu.item_archived` (PII-free outbox + transactional audit) | 197 real PostgreSQL 17.7 + Redis 7.4.7 tests (`apps.orders`, `apps.workspaces`, `apps.integrations`), 20 OpenAPI contract tests, `ruff`, `gitleaks`, 184 Playwright E2E (0 failed, 9 skipped) | 2026-12-28: Independent `Gemini Neon (Medium)` review findings fixed (`menuApi.ts` empty POST body, `guestPhone` `maxLength=32`). [Spec](../specs/064-menu-items-availability/spec.md), [plan](../specs/064-menu-items-availability/plan.md), [tasks](../specs/064-menu-items-availability/tasks.md). |
| P11.02 | Submit an order with price snapshots | Locally verified | `apps/orders` (`OrderSequence`, `Order`, `OrderLineItem`, pure stdlib `domain/order_pricing.py`, exact integer minor-unit math, immutable price/name snapshots, lock order `Workspace -> OrderSequence -> MenuItem (ORDER BY id ASC) -> Order`, mandatory caller-scoped `Idempotency-Key`, SHA-256-only `public_status_token_digest` verified via `hmac.compare_digest`) | Bilingual AR/EN RTL/LTR order creation in `WorkspaceOrders` + `PublicMenuOrder` cart/guest submit with per-attempt `Idempotency-Key` retry/reset & in-memory-only one-time `public_status_token` (zero `localStorage`/`sessionStorage`) | Dual-channel `POST /v1/orders` + public `POST /v1/public/profiles/{slug}/orders` & `GET /v1/public/profiles/{slug}/orders/{order_id}` (`X-Order-Token`, zero PII) | `order.submitted` (PII-free outbox + transactional audit; raw token never stored) | Covered by 197 PostgreSQL 17.7 + Redis tests (incl. 4 `TransactionTestCase` concurrency tests: sequential numbering, duplicate `Idempotency-Key`, archive vs submit) + 184 Playwright E2E | 2026-12-28: **P11 Exit Check passed** — menu-to-order workflow with duplicate submission protection, immutable price snapshots, and cross-channel webhook verification. [Spec](../specs/065-order-submission-snapshots/spec.md), [plan](../specs/065-order-submission-snapshots/plan.md), [tasks](../specs/065-order-submission-snapshots/tasks.md). |
| P11.03 | Process and complete orders | Locally verified | `apps/orders` (pure stdlib `domain/transitions.py` `submitted -> confirmed -> preparing -> ready -> completed` & pre-completion `cancelled`, `orders:{read,write}` RBAC & scopes, O(1) `prefetch_related("line_items")` + signed cursor pagination) | Bilingual AR/EN RTL/LTR `WorkspaceOrders` queue (status filter, cursor pagination, immutable snapshot detail, `confirm`/`prepare`/`ready`/`complete` & `<dialog>` `cancel`, `409`/`412` recovery, authority-loss concealment) | Dual-channel `GET /v1/orders`, `GET /v1/orders/{id}`, `POST /v1/orders/{id}/{confirm,prepare,ready,complete,cancel}` (`ETag`/`If-Match`, optional `Idempotency-Key`) | `order.confirmed`, `order.preparing`, `order.ready`, `order.completed`, `order.cancelled` (PII-free outbox + transactional audit) | Covered by 197 PostgreSQL 17.7 + Redis tests (incl. O(1) query-count guard & concurrent `If-Match` transition race) + 20 OpenAPI tests + 184 Playwright E2E | 2026-12-28: Independent `Gemini Neon (Medium)` DDD/security/concurrency/contract audit completed and findings resolved. [Spec](../specs/066-order-processing-completion/spec.md), [plan](../specs/066-order-processing-completion/plan.md), [tasks](../specs/066-order-processing-completion/tasks.md). |

### P12 — Cases and documents

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P12.01 | Manage cases and parties | Locally verified | `apps/legal` (`CaseSequence`, `Case`, `CaseParty`, `0001_initial`, pure stdlib `domain/{transitions,case_validation}.py`, `legal` entitlement & `legal_{cases,documents,tasks}:{read,write}` RBAC via `workspaces/0018`, `bigint` scopes `2^34..2^39` max `1099511627775` via `integrations/0021`, fail-closed `ActorScope`) | Bilingual AR/EN RTL/LTR `WorkspaceCases` (case CRUD, filters, cursor pagination, status transitions `<dialog>`, parties CRUD with optional customer link, embedded Documents/Tasks tabs, entitlement gating, authority-loss concealment) | Dual-channel `/v1/cases`, `/v1/cases/{id}`, `/v1/cases/{id}/{start,hold,close,reopen,archive}` (empty POST), `/v1/cases/{id}/parties`, `/v1/cases/{id}/parties/{party_id}` (`ETag`/`If-Match`, optional `Idempotency-Key`; 168 OpenAPI paths / 222 ops total) | `case.{created,updated,status_changed,archived}`, `case_party.{added,updated,removed}` (strictly opaque-ID, PII-free outbox + transactional audit) | 203 real PostgreSQL 17.7 + Redis 7.4.7 tests (`apps.legal`, `apps.workspaces`, `apps.integrations`), 21 OpenAPI contract tests, `ruff`, `gitleaks`, 189 Playwright E2E (0 failed, 9 skipped) | 2026-12-28: Independent `Gemini Neon (Medium)` security/privacy/DDD/concurrency/contract review **APPROVED**. [Spec](../specs/067-cases-and-parties/spec.md), [plan](../specs/067-cases-and-parties/plan.md), [tasks](../specs/067-cases-and-parties/tasks.md). |
| P12.02 | Authorize private document access | Locally verified | `apps/legal` (`CaseDocument`, `CaseDocumentAccess`, hardened `LocalPrivateDocumentStorage` with root containment, symlink/`O_NOFOLLOW` guards, atomic `0o600` temp-file write, lock-free streaming upload before `transaction.atomic()` w/ orphan cleanup, fail-closed `restricted` visibility denying/omitting API credentials, auto `manage` grant for non-owner uploaders) | Bilingual AR/EN RTL/LTR `WorkspaceCaseDocuments` (`FormData` multipart upload, `restricted`/`case_team` badges, authorized Blob download w/ immediate `URL.revokeObjectURL`, grant/revoke `<dialog>`, archive `<dialog>`, document-scoped `403` handling) | Dual-channel `POST /v1/cases/{id}/documents` (`multipart/form-data`, bypasses 8KB JSON limit, max 5 MiB), `GET /v1/cases/{id}/documents`, `GET`/`PATCH /v1/cases/{id}/documents/{doc_id}`, `GET .../download` (`attachment`, `nosniff`, `private, no-store`), `grants` CRUD, `archive` | `case_document.{uploaded,updated,archived,access_granted,access_revoked}` (ZERO filename, `storage_key`, `content_type`, digest, or content) | Covered by 203 PostgreSQL 17.7 + Redis tests (incl. >8KB multipart, restricted credential denial/omission, immediate revoke denial, traversal guard, orphan cleanup, PII-free event/audit proof, P12 exit check) + 189 Playwright E2E | 2026-12-28: **P12 Exit Check passed** — full case -> party -> restricted document -> grant/download/revoke -> task -> complete workflow with minimal event payloads. [Spec](../specs/068-private-documents/spec.md), [plan](../specs/068-private-documents/plan.md), [tasks](../specs/068-private-documents/tasks.md). |
| P12.03 | Track tasks and deadlines | Locally verified | `apps/legal` (`CaseTask`, pure stdlib `domain/task_validation.py`, `todo -> in_progress -> completed` & pre-completion `cancelled`, URL-safe base64url signed cursor pagination, O(1) `select_related("case")`) | Bilingual AR/EN RTL/LTR `WorkspaceCaseTasks` (case-scoped list/create & workspace deadline queue with `status`/`priority`/`assigned_to_me`/`overdue` filters, cursor pagination, `<dialog>` `start`/`complete`/`cancel`, `legal-tasks-updated` sync) | Dual-channel `/v1/cases/{id}/tasks`, `/v1/case_tasks`, `/v1/case_tasks/{task_id}`, `/v1/case_tasks/{task_id}/{start,complete,cancel}` (`ETag`/`If-Match`, optional `Idempotency-Key`) | `case_task.{created,updated,completed,cancelled}` (strictly opaque-ID, PII-free outbox + transactional audit) | Covered by 203 PostgreSQL 17.7 + Redis tests (incl. overdue/assigned_to_me filters, O(1) query guard, transitions) + 21 OpenAPI contract tests + 189 Playwright E2E | 2026-12-28: Independent `Gemini Neon (Medium)` review **APPROVED**. [Spec](../specs/069-case-tasks-deadlines/spec.md), [plan](../specs/069-case-tasks-deadlines/plan.md), [tasks](../specs/069-case-tasks-deadlines/tasks.md). |

### P13 — Organization scheduling

| ID | Feature | Status | Domain / runtime | UI | API | Webhooks | Tests | Evidence / blocker |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P13.01 | Manage departments and provider assignments | Locally verified | `apps/catalog` (`DepartmentProviderAssignment`, pure stdlib domain validators, atomic primary-department demotion under `Workspace -> Membership -> IdempotencyRecord -> Provider -> DepartmentProviderAssignment`, fail-closed `ActorScope` + `Exists` O(1) org-scope filtering, `workspaces/0019` audit) | Bilingual AR/EN RTL/LTR `WorkspaceProviders` (cascading branch/department filters, department assignment CRUD, primary promote/demote with `If-Match`, solo-workspace empty state, `409`/`412`/`404` handling) | Dual-channel `/v1/department_provider_assignments`, `/v1/department_provider_assignments/{id}` (`ETag`/`If-Match`, `Idempotency-Key`), `branch_id`/`department_id` filters on `/v1/providers` & `/v1/provider_assignments` (`170` paths / `226` ops) | `assignment.changed` (PII-free outbox + transactional `WorkspaceAuditEntry`) | 63 `pytest` policy/OpenAPI/staging tests + 10 PostgreSQL + Redis tests (incl. concurrent primary-promotion race, O(1) query-count) + 6 Playwright E2E (EN LTR + AR RTL 320px/1280px) | 2026-12-28: Independent `Gemini Neon (Medium)` review **APPROVED**. [Spec](../specs/070-department-provider-assignments/spec.md), [plan](../specs/070-department-provider-assignments/plan.md), [tasks](../specs/070-department-provider-assignments/tasks.md). |
| P13.02 | Authorize cross-workspace free/busy sharing | Locally verified | `apps/booking` (`FreeBusyGrant`, pure stdlib `domain/free_busy.py`, `FreeBusyService`, deadlock-free acting-workspace-only lock order, O(1) coalesced opaque 3-key busy intervals, fail-closed `404` on pending/revoked/expired/unrelated grants, `workspaces/0020` audit + `READ`/`MANAGE_FREE_BUSY_GRANTS` RBAC) | Bilingual AR/EN RTL/LTR `WorkspaceFreeBusySharing` (owner outgoing grant creation, direction/status filters, incoming Accept, accessible `<dialog>` Revoke, operator 1–7 day opaque busy-block query with `"Unavailable"` / `"غير متاح"` only, `403 entitlement_required` handling) | Dual-channel `/v1/free_busy_grants`, `/v1/free_busy_grants/{id}`, `/v1/free_busy_grants/{id}/{accept,revoke}` (`ETag`/`If-Match`, `Idempotency-Key`), `GET /v1/cross_workspace_free_busy` (`175` paths / `232` ops) | `free_busy_grant.{created,accepted,revoked}` (PII-free outbox + transactional audit strictly in acting workspace) | 52 `pytest` policy/OpenAPI/staging tests + 10 PostgreSQL + Redis tests (incl. privacy zero-leak, O(1) query-count, revoke-vs-accept & revoke-vs-query races) + 16 Playwright E2E (EN LTR + AR RTL 320px/1280px) | 2026-12-28: Independent `Gemini Neon (Medium)` review & privacy audit **APPROVED**. [Spec](../specs/071-cross-workspace-free-busy/spec.md), [plan](../specs/071-cross-workspace-free-busy/plan.md), [tasks](../specs/071-cross-workspace-free-busy/tasks.md). |
| P13.03 | Coordinate rooms, transfers and waitlists | Locally verified | Bounded room coordination, atomic appointment transfers and scoped waitlist promotion/cancellation; live authorization on idempotent replays | Bilingual AR/EN organization scheduling panel integrated with the API | Session and Bearer room coordination, transfer and waitlist endpoints; OpenAPI 181 paths / 239 operations | PII-free `appointment.transferred`, `waitlist.updated` | 648 PostgreSQL-backed backend tests on an earlier snapshot, 40 focused PostgreSQL/Redis tests after final fixes, browser regressions and live disposable-staging flow | 2026-12-28: P13 Exit Check passed; independent final review approved. See [tasks](../specs/072-rooms-transfers-waitlists/tasks.md) and [verification](../specs/072-rooms-transfers-waitlists/verification.md). |

## Dependencies and open decisions

- P0 requires a reproducible PostgreSQL and Redis environment, frontend checks and CI. The initialization report records these as pending.
- P2 requires a credential model and documented scopes. Verify the complete sandbox path before relying on it in P3.
- Public P4 bookings follow the existing P3 identity policy. A pending request reserves its slot through a workspace-configured approval deadline. The workspace configures the public cancellation and reschedule cutoff.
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

## P2.01 workspace credentials evidence

2026-12-23, local `feat/workspaces` working tree based on `c074854`.
Verification used Python 3.12.10, Node 24.24.0, Chromium, PostgreSQL and Redis
in disposable Docker Compose projects with synthetic workspaces.

| Criterion | Local evidence |
| --- | --- |
| SC-001 | Arabic and English Chromium fixtures passed issuance, pagination, rotation, revocation, confirmation, copy, retry and secret cleanup on visibility or authority changes. Delayed responses were fenced. |
| SC-002 | API tests passed workspace and owner isolation, session and bearer separation, scope checks, cursor validation and credential-derived self-inspection. |
| SC-003 | Independent PostgreSQL connections verified same-key retries, competing rotations and revocation, authority revalidation and rollback. Expiry and revoked authentication boundaries passed. |
| SC-004 | Redis admission and outage tests, captured log and response privacy checks, and durable storage checks passed. The live private proxy probe verified reviewer authentication and blocked self-inspection. |
| SC-005 | The additive migration preserved seeded workspace, membership and event values and created no default credentials or lifecycle entries. Existing regression tests passed. |

`bash scripts/verify-backend.sh` passed 167 Django tests, 15 staging contract
tests, Ruff, migration drift and runtime probes.
`python3 scripts/verify-staging-local.py` passed the private staging probe.
Frontend checks passed with 66 Chromium tests. Browser workflow tests used
HTTP fixtures, and the staging probe exercised the local proxy.

```sh
pre-commit run --all-files
gitleaks detect --no-git --source . --redact
uv export --locked --all-groups --no-hashes --format requirements-txt --output-file /tmp/modora-p201-requirements.txt
uv run pip-audit --no-deps --disable-pip -r /tmp/modora-p201-requirements.txt
cd frontend
npm ci
npm exec playwright install chromium
npm run format:check
npm run lint
npm run typecheck
npm run build
npm run test:e2e
```

Pre-commit also passed on explicitly selected changed Python and shell files.
The secret scan and locked dependency audit found no issues. No hosted or
production environment was used.

## P2.02 OpenAPI, error and pagination evidence

2026-12-23, local working tree. Verified via `bash scripts/verify-backend.sh`
(exit 0) and `gitleaks detect --no-git --source . --redact` (no leaks found).

- `ruff-check`: All checks passed; `ruff-format`: 173 files already formatted.
- `staging-contract-tests`: 15 passed in 0.07s.
- `openapi-contract-tests`: 14 passed in 0.72s (OpenAPI 3.1.0, `$ref` integrity, live Django URL-resolver drift check, `Modora-Request-Id` echo/generation, unified RFC 9457 AR/EN `type: "/errors/<code>"` + `errors[]`, cursor pagination).
- `database-tests`: 167 passed in 35.953s (0 failed, system check 0 issues; `model-drift`, `migrate`, `migration-check`, `runtime`, `health`, `worker` passed).
- API DDD boundary check: `CLEAN: no boundary violations in api/`.

## P2.03 shared rate limits and idempotency evidence

2026-12-23, local working tree. Verified via `bash scripts/verify-backend.sh`
(exit 0, 1m31s) and `gitleaks detect --no-git --source . --redact` (no leaks found, 3.12 MB scanned).

- `ruff-check`: All checks passed; `ruff-format`: 180 files already formatted.
- `staging-contract-tests`: 15 passed in 0.07s; `openapi-contract-tests`: 14 passed in 0.79s.
- `model-drift`, `migrate` (incl. `integrations.0003_idempotency_record`), `migration-check`: passed.
- `database-tests`: 179 passed in 33.459s (+12 new P2.03 tests covering shared multi-instance Redis limits, fail-closed outage, `IdempotencyRecord` constraints, concurrency, and bounded batch cleanup).
- `runtime`, `health`, `worker`: Worker probe passed.
- DDD layer boundaries: `CLEAN: domain/ pure Python` and `CLEAN: api/ boundaries`.

## P2.04 webhook subscriptions evidence

2026-12-23, local working tree. Verified end to end (backend + frontend).

- Backend (`bash scripts/verify-backend.sh`, exit 0): `ruff-check` passed, `ruff-format` (189 files), `staging-contract-tests` (15 passed in 0.07s), `openapi-contract-tests` (14 passed in 0.64s; 25 `/v1/` paths, 29 ops), `model-drift`, `migrate` (incl. `integrations.0004_webhook_endpoints`, `webhook_ep_ws_order_idx`), `migration-check`, `database-tests` (**186 passed in 36.633s**, +7 new P2.04 tests covering SSRF, Fernet encryption, RBAC, isolation, and concurrent rotation), `runtime`, `health`, `worker` passed.
- Frontend: `npm run format:check`, `npm run lint`, `npm run typecheck`, `npm run build` (91ms), and `npm run test:e2e` (**72 passed in 8.0s**, +6 new `workspace-webhooks.spec.ts` EN/AR 320px/1280px tests).
- Security & DDD: `CLEAN: domain/ pure Python`, `CLEAN: api/ boundaries`, `CLEAN: no unsafe storage/DOM/log sinks`, and `gitleaks detect --no-git --source . --redact` (no leaks found, 3.29 MB scanned).

## P2.05 event delivery and retries evidence

2026-12-23, local working tree. Verified via `bash scripts/verify-backend.sh`
(exit 0, 1m31s) and `gitleaks detect --no-git --source . --redact` (no leaks found, 3.40 MB scanned).

- `ruff-check`: All checks passed; `ruff-format`: 194 files already formatted.
- `staging-contract-tests`: 15 passed in 0.07s; `openapi-contract-tests`: 14 passed in 0.62s.
- `model-drift`, `migrate` (incl. `integrations.0005_webhook_deliveries`), `migration-check`: passed.
- `database-tests`: 191 passed in 39.288s (+5 new P2.05 tests in `apps/integrations/tests/test_delivery_pipeline.py`; `EventTransactionTests.test_requires_transaction` fix verified, system check 0 issues).
- `runtime`, `health`, `worker`: Worker probe passed.
- DDD layer boundaries: `CLEAN: domain/ pure Python` and `CLEAN: api/ boundaries`.

## P2.06 delivery inspection and replay evidence

2026-12-23, local working tree. Verified end to end (backend + frontend, zero new migrations).

- Backend (`bash scripts/verify-backend.sh`, exit 0, 1m31s): `ruff-check` passed, `ruff-format` (197 files), `staging-contract-tests` (15 passed in 0.07s), `openapi-contract-tests` (14 passed in 0.60s; 28 `/v1/` paths, 32 ops), `model-drift`, `migrate`, `migration-check`, `database-tests` (**192 passed in 39.966s**, system check 0 issues), `runtime`, `health`, `worker` passed.
- Frontend: `npm run format:check`, `npm run lint`, `npm run typecheck`, `npm run build` (100ms), and `npm run test:e2e` (**77 passed in 8.4s**, +5 new `workspace-webhook-deliveries.spec.ts` EN/AR 320px/1280px tests).
- Security & DDD: `CLEAN: domain/ pure Python`, `CLEAN: api/ boundaries`, `CLEAN: no unsafe storage/DOM/log sinks`, and `gitleaks detect --no-git --source . --redact` (no leaks found, 3.48 MB scanned).

## P2.07 sandbox and developer quickstart evidence

2026-12-23, local working tree. Verified via `bash scripts/verify-backend.sh`
(exit 0, 1m34s) and `gitleaks detect --no-git --source . --redact` (no leaks found, 3.50 MB scanned).

- `ruff-check`: All checks passed; `ruff-format`: 202 files already formatted.
- `staging-contract-tests`: 15 passed in 0.09s; `openapi-contract-tests`: 14 passed in 0.70s.
- `model-drift`, `migrate`, `migration-check`: passed (zero new migrations).
- `database-tests`: 194 passed in 42.333s (+2 new `apps/integrations/tests/test_seed_sandbox.py` tests, system check 0 issues).
- `runtime`, `health`, `worker`: Worker probe passed; `scripts/verify-sandbox-quickstart.py` compiled cleanly (`py_compile OK`).
- Deliverables: `apps/integrations/management/commands/seed_sandbox.py`, `docs/developer-quickstart.md` (placeholders verified `gitleaks`-clean), `scripts/verify-sandbox-quickstart.py`.
- DDD layer boundaries: `CLEAN: domain/ pure Python` and `CLEAN: api/ boundaries`.

## P2.08 workspace settings E2E and P2 Exit Check evidence

2026-12-23, local working tree. Verified via `bash scripts/verify-backend.sh`
(exit 0, 1m40s), `gitleaks detect --no-git --source . --redact` (no leaks found, 3.54 MB scanned), and frontend suite (**81 passed in 9.1s**, +4 new `workspace-settings-cross-channel.spec.ts` EN/AR 320px/1280px tests).

- `ruff-check`: All checks passed; `ruff-format`: 203 files already formatted.
- `staging-contract-tests`: 15 passed in 0.08s; `openapi-contract-tests`: 14 passed in 0.69s (28 `/v1/` paths, 32 ops).
- `model-drift`, `migrate`, `migration-check`: passed (zero new migrations in P2.08).
- `database-tests`: **195 passed in 46.520s — OK** (0 failed, 0 errors, system check 0 issues; `WorkspaceSettingsPhase2ExitCheckTests.test_all_six_phase2_exit_criteria` and `SettingsContractTests.test_transport_and_session` green).
- `runtime`, `health`, `worker`: Worker probe passed; `scripts/verify-sandbox-quickstart.py` compiled cleanly (`py_compile OK`).
- DDD layer boundaries: `CLEAN: domain/ pure Python` and `CLEAN: api/ boundaries`.
- Frontend: `npm run format:check`, `npm run lint`, `npm run typecheck`, `npm run build` (95ms), and `npm run test:e2e` (**81 passed in 9.1s**, +4 new `workspace-settings-cross-channel.spec.ts` tests).


## P8–P13 QA Remediation Evidence (2026-12-28)

Branch `057-lead-capture` (base commit `9e1267e`). All seven findings (`QA-01` through `QA-07`) from `QA_REPORT_P8_P13.md` were remediated, tested, and reconciled in `QA_REMEDIATION_P8_P13_REPORT.md`:

- **QA-01 (High)**: Explicit Nginx staging routes for P10–P12 APIs + `/v1/` catch-all 404 before SPA fallback; live staging workflows passed for sandbox checkout/webhook, menu-to-order/recovery, and legal cases/documents.
- **QA-02 (High)**: Dedicated environment-provided AES-256-GCM encryption (`LEGAL_DOCUMENT_ENCRYPTION_KEY`), persistent `legal_documents` volume owned by UID `10001`, Nginx `client_max_body_size 6m`, verified at `5 MiB - 1`, `5 MiB`, `5 MiB + 1` (413), revocation, and across `web` container recreation.
- **QA-03 (High)**: PostgreSQL row-locked payable balance reservations across pending/unknown payment attempts, distinct idempotency keys, gateway switches, elapsed checkouts, and contradictory late settlement recovery.
- **QA-04 (Medium)**: Watermark-based (`capacity_released_through`) bounded lazy expiry releasing all overdue seats across `0/1/99/100/101+` holds with persistent cleanup on failed admission and exactly-once audit/event emission.
- **QA-05 (Medium)**: Authorized, audited refund reconciliation endpoint (`POST /v1/payments/refunds/{id}/reconcile`) and Celery task (`payments.reconcile_unknown_refunds`) using authoritative gateway status verification.
- **QA-06 (High)**: `scripts/verify-backend.sh` now executes `apps.orders.tests`, `apps.legal.tests`, explicit P11/P12 exit discovery checks, and all 5 pytest-style phase policy suites.
- **QA-07 (Medium)**: Verified-Modora-account-bound public order recovery (`account_recovery: true`, `GET /v1/public/profiles/{slug}/orders`, `POST .../recover`) rotating SHA-256 status tokens without replaying plaintext tokens.

Verification results: `bash scripts/verify-backend.sh` passed (**708** Django PostgreSQL/Redis tests, **44** pytest policy tests, **23** OpenAPI tests, **18** staging contract tests, **7** plan-access tests, 0 model drift, runtime health & worker smoke); frontend `format:check`, `lint`, `typecheck`, `build`, and **201** Chromium E2E tests passed; `python3 scripts/verify-staging-local.py` passed; `gitleaks` (0 leaks), `shellcheck`, and AST layer boundary scan (92 API, 75 domain, 0 violations) passed. Release decision: **CONDITIONAL PASS** (gated only on external live XCash/Easy Cash contracts/credentials and production deployment prerequisites).
