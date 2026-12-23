# Implementation Plan — P1.02 Account Sessions

**Branch** `006-account-sessions`\
**Date** 2026-12-23\
**Spec** [Feature specification](spec.md)

## Summary

Allow a verified platform account to sign in from the bilingual shell, open a private account view, deliberately continue a live session and sign out here or everywhere. Reuse the P1.01 credential, Django password and CSRF facilities, Redis admission and existing browser proxies. Store platform sessions in PostgreSQL with a separate opaque browser cookie. Release remains gated by the existing P0 acceptance.

## Technical Context

**Language/Version**: Existing Python 3.12 and TypeScript with Node from `frontend/.nvmrc`

**Primary Dependencies**: Existing Django 5.2, DRF serializers, Celery, Redis client, React, React Query, Vite and Playwright

**Storage**: Existing PostgreSQL 17 and Redis 7.4

**Testing** Real PostgreSQL `TransactionTestCase`, enforced-CSRF Django clients, shared Redis process tests, and Playwright fixtures in CI with live Chromium on the owned registration stack.

**Target Platform** Linux Docker runtime and same-origin desktop/mobile-width browsers in Arabic and English.

**Project Type**: Existing modular monolith with React browser client

**Performance Goals** One indexed passive-session query joining the account and credential. Bound expensive sign-in checks by shared admission and cleanup to 500 rows per run.

**Constraints** 15-minute idle and 8-hour absolute lifetimes, no refresh from passive reads, no workspace authority, no credentials in logs, no new dependencies.

**Scale/Scope** Two frontend routes and six platform browser operations. No workspace operation, Developer API key, outbound webhook or account recovery endpoint.

## Constitution Check

`.specify/memory/constitution.md` remains the Spec Kit template. Apply the repository's operative engineering rules in [AGENTS.md](../../AGENTS.md), [Layer Responsibilities](../../docs/architecture.md#layer-responsibilities) and the local coding restrictions used by the prior plan.

| Gate | Design result |
| --- | --- |
| Layered modular monolith | Pass. Pure domain rules, use cases and ORM in application, infrastructure adapters behind wiring, and HTTP translation and auth in API. |
| Tenant isolation | Pass. Resolve account only from verified credentials or the platform cookie. Derive revocation scope from the caller. No workspace identity, roles, entitlements or events are granted. |
| Sessions, CSRF and throttling | Pass. Enforce both deadlines in the server on every protected lookup, rotate on fresh sign-in, guard browser mutations including anonymous login, and fail closed on admission outages. |
| Transactions and resource bounds | Pass. Check Redis and password before opening the issuance transaction, use one credential lock order, bound cleanup, and persist server-side authority in PostgreSQL. |
| Existing data and release evidence | Pass for planning. Adopt an additive migration and verify existing identity data and framework sessions. Record local and hosted evidence separately. Hosted delivery approval remains open. |

Post-design review found no unresolved gate failures. The [research decisions](research.md), [data model](data-model.md), and [browser/API contract](contracts/sessions.md) specify the implementations of these rules.

## Project Structure

### Documentation

```text
specs/006-account-sessions/
├── spec.md
├── checklists/requirements.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/sessions.md
└── tasks.md
```

### Source code

```text
apps/identity/
├── models.py
├── migrations/0002_platformsession.py
├── domain/session_policy.py
├── application/{ports,sessions}.py
├── infrastructure/{credentials,rate_limits,session_tokens}.py
├── bootstrap.py
├── api/{serializers,session_views,transport,urls,views}.py
├── tasks.py
└── tests/{test_contract,test_session_contract,test_session_policy,
           test_session_lifecycle,test_session_concurrency,test_rate_limits}.py
modora/settings.py
tests/{integration_settings,test_migration_upgrade}.py
compose.yaml
compose.staging.yaml
.env.example
frontend/
├── src/{App,main}.tsx
├── src/i18n/{document,messages}.ts
├── src/registration/RegistrationPage.tsx
├── src/session/{api.ts,SignInPage.tsx,AccountPage.tsx}
├── src/styles.css
├── tests/session.spec.ts
└── scripts/{registration-live,session-live}.mjs
scripts/{verify-registration-local,verify-staging-local}.py
docs/{development,project-status}.md
```

**Structure decision** Extend the existing identity module and shell. Keep the existing URLs and registration services with their same behavior. Both Vite and staging Nginx already pass the identity prefix. Use their current routes, listener controls and sanitization. [Stage contract](../004-ci-isolated-staging/quickstart.md)

## Design by Layer

| Layer | Implementation |
| --- | --- |
| Domain | `session_policy.py` owns idle and absolute durations, strict live checks and the capped idle deadline. Reuse P1.01 `canonical_address` and `normalize_password`. |
| Application | `sessions.py` owns `sign_in`, `current`, `record_activity`, `revoke_current`, `revoke_all`, account-scoped revocation, and `purge_expired`. Return a small typed application result for current state, containing account identity internally and explicit public fields for the API to serialize. Use an injected clock with `django.utils.timezone.now` in production wiring. Use the same linked credential lock for session writes and the future credential-change use case. Check live status without refreshing it. |
| Infrastructure | Extend `credentials.py` with sign-in validation and a cached, matching-cost dummy password hash using Django's configured hasher, initialized on the same path for all admitted attempts. Verify using Django's hasher without updating credentials. Add the existing atomic Redis logic for sign-in budgets in a separate namespace and implement opaque tokens and digesting in `session_tokens.py`. |
| API | `session_views.py` owns the six operations, session cookie and CSRF response, and maps errors to the session contract. `serializers.py` checks exact JSON shape, field types and raw length. Share the existing locale, trusted-source and duplicate-key transport helpers via `transport.py`. API code obtains services from `bootstrap.py` and imports no models, domain rules or concrete adapters. |
| Persistence and entry points | Use the additive migration, indexes and constraint in the data model. `identity.purge_platform_sessions` calls the bounded application operation and returns a count only. Register its hourly schedule in `CELERY_BEAT_SCHEDULE`. It runs wherever the existing identity Beat schedule runs. No worker topology change is needed. |
| Frontend | Add two pathname routes and route-aware language/title behavior. Use the session API wrapper for same-origin calls and in-memory state for the protected page. Gate rendering and lifecycle revalidation explicitly. Reuse existing typography, controls and RTL styles. |

### Runtime settings

Use the configured identity origin and source trust from P1.01. Add Django CSRF middleware and the session-specific failure response, leaving the existing exempt registration transport and `/healthz` available. Keep Django session middleware and its operational cookie independent. Set both platform and CSRF cookies to Secure by default. Only allow the explicit loopback HTTP option for the three approved HTTP loopback hostnames. Base Compose passes the flag with a default of off and passes the identity origin already used by Vite. The local env example and disposable harness explicitly opt in. The existing private staging overlay explicitly opts in on its published loopback origin. Check secure request scheme for HTTPS and rely only on trusted TLS deployment settings when such routing is approved.

### Implementation sequence

1. Confirm the existing registration and migration baseline. Add the session policy and additive model, preserve the earlier migration test, and establish common browser transport and secure-by-default settings.
2. Deliver sign-in and passive account status end to end. Add shared admission and all credential rejection paths before enabling sign-in.
3. Add deliberate activity and exact expiry checks. Gate both protected reads and writes from their first implementation.
4. Add current and all-session revocation, concurrency checks and bounded cleanup. Run live browser, staging and CI-equivalent checks, then record local evidence in the ledger.

### Acceptance traceability

| Story and criteria | Required evidence |
| --- | --- |
| US1 and SC-001 | Real backend sign-in and passive-current contract tests. Live bilingual Chromium at both viewport widths and fixture-based UI tests including no private content before authority. |
| US2 and SC-002 | Controlled-clock PostgreSQL checks with both strict deadline boundaries, capped continuation and unchanged passive state. Browser verifies the only deliberate touch action. |
| US3 and SC-003 | Three independent live browser contexts and PostgreSQL concurrency with separate DB connections for continuation vs. revocation and credential change vs. issuance. |
| SC-004 and FR-010 | Real shared Redis, enforced-CSRF contract tests, registration and migration regressions, and bounded cleanup. [Acceptance quickstart](quickstart.md) |
