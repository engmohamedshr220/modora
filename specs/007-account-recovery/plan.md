# Implementation Plan — P1.03 Recover Account Access

**Branch** `007-account-recovery`\
**Date** 2026-12-23\
**Input** [Feature specification](spec.md)

## Summary

Add bilingual email-code password recovery to the existing platform identity module. A successful reset changes the existing credential, consumes the recovery proof, revokes that account's sessions and schedules one confirmation in a single PostgreSQL transaction. The existing Celery worker and Beat process deliver codes and confirmations from durable state. The normal sign-in path restores access.

## Technical Context

**Language/Version**: Python 3.12 and TypeScript with the repository's pinned Node version\
**Primary Dependencies**: Django, Django REST Framework, Celery, Redis, cryptography, React and Vite\
**Storage**: PostgreSQL and Redis\
**Testing** Existing Django identity suites on real PostgreSQL and Redis, Playwright fixtures and live Chromium with Mailpit\
**Target Platform** Existing local Docker runtime and same-origin HTTPS identity browser flow\
**Project Type**: Web application with a modular-monolith backend\
**Performance Goals** Admission before proof and password work, delayed SMTP outside browser latency, indexed sweeps in batches of 100 and short credential transactions\
**Constraints** Exact 15-minute expiry, account-state privacy, server-enforced limits, secure browser POSTs, bilingual RTL/LTR and private operational records\
**Scale/Scope** One browser page, three same-origin identity POST operations and one additive migration. Recovery grants no Developer API, workspace authority or workspace webhook.

## Constitution Check

The Spec Kit constitution file is still an unfilled template. The project gates come from [AGENTS.md](../../AGENTS.md), [engineering restrictions](../../MODORA_CODING_RESTRICTIONS.md) and the [layer responsibilities](../../docs/architecture.md#layer-responsibilities).

| Gate | Pre-design and post-design result |
| --- | --- |
| Identity ownership and DDD | Pass. Application owns authorization and transactions. The domain owns state and time rules. API code uses application services and infrastructure provides adapters. |
| Concurrency and safe retries | Pass. Credential-first row locking coordinates with sign-in. One active slot per account and one confirmation intent per completed generation are enforced in PostgreSQL. |
| Security and bounded work | Pass. Shared quotas, browser CSRF, account-state-neutral acknowledgements, purpose-bound proof, redaction and bounded mail retention are specified. |
| Compatibility and evidence | Pass at design review. The additive migration preserves existing rows. Backend, browser and staging acceptance remain implementation checkpoints. |
| Hosted delivery | Open. [P0.04 acceptance](../004-ci-isolated-staging/tasks.md) and an authorized staging rehearsal remain prerequisites for delivery. |

## Project Structure

### Documentation

| Artifact | Scope |
| --- | --- |
| [Research](research.md) | Reuse decisions, exact limits, response timing, delivery and configuration |
| [Data model](data-model.md) | Recovery row, state transitions, locking, expiry and migration |
| [Browser contract](contracts/browser-api.md) | Request/response, guard, locale and email behavior |
| [OpenAPI](contracts/account-recovery.openapi.yaml) | Internal browser API operations and schemas |
| [Quickstart](quickstart.md) | Local acceptance commands and SC-001 to SC-005 |
| [Tasks](tasks.md) | Ordered implementation and verification checkpoints |

### Source Code

| Location | Responsibility |
| --- | --- |
| `apps/identity/domain/recovery_policy.py` | Recovery lifetime, delivery rules, expiry and eligibility |
| `apps/identity/application/recovery.py` | Recovery request, resend and completion, shared admission and credential-first transactions |
| `apps/identity/application/recovery_delivery.py` | Bounded mail claims, retry, cleanup and job selection |
| `apps/identity/application/ports.py`, `apps/identity/bootstrap.py` | Recovery mail and proof dependencies, service assembly and the existing account-revocation operation |
| `apps/identity/infrastructure/credentials.py`, `mail.py`, `queue.py`, `rate_limits.py` | Purpose-bound code protection, SMTP, Celery publication and isolated Redis admission |
| `apps/identity/models.py`, `apps/identity/migrations/0003_passwordrecoverychallenge.py` | Django model, constraints and indexes |
| `apps/identity/api/recovery_views.py`, `serializers.py`, `session_transport.py`, `session_views.py`, `urls.py` | Recovery HTTP translation and shared browser access controls |
| `apps/identity/tasks.py`, `modora/settings.py` | Existing worker and Beat bindings, limits and support inbox setting |
| `frontend/src/recovery/`, `frontend/src/App.tsx`, `frontend/src/session/SignInPage.tsx`, `frontend/src/i18n/messages.ts` | In-memory recovery UI, route, sign-in link and localized messages |
| `apps/identity/tests/`, `frontend/tests/`, `frontend/scripts/`, `scripts/` | Unit, PostgreSQL, Redis, browser and private staging acceptance |

**Structure decision** Keep recovery in Identity alongside registration and sessions. Use one recovery table, one worker delivery path for codes and notices, and the existing transactional and browser boundaries.

### Application Entry Points

- `RecoveryService.issue(email, locale, source)` implements request and resend with the same admission and replacement rule. `RecoveryService.complete(email, code, password, password_confirmation, locale, source)` owns proof and password checks and the reset transaction. Wire them with `recovery_service()` in Identity bootstrap.
- `RecoveryDeliveryService.deliver(generation)` claims, sends and finishes one code or notice. `RecoveryDeliveryService.sweep()` clears/deletes stale rows and publishes due generation UUIDs. Bootstrap exposes `recovery_delivery_service()`. The Celery names are `identity.deliver_recovery` and `identity.sweep_recovery`.
- Reuse `DependencyUnavailable`, `InvalidInput` and `RateLimited` at the application boundary. Define `InvalidRecoveryCode`, `InvalidRecoveryPassword` and `PasswordConfirmationMismatch` in `apps/identity/application/ports.py`. Pass account revocation from `SessionService.revoke_account` into recovery so bootstrap remains the dependency wiring point.

## Implementation Phases

1. Add shared recovery policy, state, infrastructure bindings and the additive migration.
2. Deliver US1 from sign-in through reset, including session revocation, durable notices, limits and the real mail path from the first runnable increment.
3. Deliver US2 with resend, address correction, retry feedback and delivery fault coverage.
4. Complete US3 with isolated real-PostgreSQL races, shared Redis tests, cross-account browser coverage and private staging diagnostics.
5. Run the [acceptance checks](quickstart.md) and record local evidence with the hosted delivery gate tracked separately.
