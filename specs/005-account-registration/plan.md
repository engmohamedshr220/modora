# Implementation Plan — P1.01 Register and Verify an Account

**Branch** `005-account-registration` | **Date** 2026-12-23 | **Spec** [spec.md](spec.md)

## Summary

Add signed-out email verification and password setup to the bilingual shell. Keep registration in `apps/identity`. Deliver codes through an async Django SMTP worker using a durable PostgreSQL challenge, and create the platform account and initial credential in one transaction after successful verification.

## Technical Context

**Language/Version**: Python 3.12, TypeScript, Node via `frontend/.nvmrc`

**Primary Dependencies**: Django 5.2, DRF, Celery, Redis client, React, Vite, Playwright and a new locked `cryptography` dependency for encrypted pending codes

**Storage**: PostgreSQL 17 for accounts and verification work. Redis 7.4 for shared limits and Celery transport

**Testing** Django contract tests with synthetic mail, PostgreSQL `TransactionTestCase` with independent connections, shared Redis tests across processes, Playwright plus a live local mailbox walkthrough

**Target Platform** Existing Docker Compose runtime and private Nginx staging. Local browser workflow uses loopback Vite.

**Project Type**: Modular monolith with a React frontend

**Performance Goals** One addressed challenge per email, short transactions, bounded mail and cleanup work. Record admission and email latency plus queue age in an isolated rehearsal.

**Constraints** Auth schema upgrades preserve existing data. No email or other network I/O while DB locks are held. Credentials and codes stay out of operational data. P1 delivery depends on the roadmap's P0 exit check.

**Scale/Scope** One public registration page and three browser actions. Sign-in, recovery, workspaces, Developer API and outbound workspace events follow separate roadmap items.

## Constitution Check

The Spec Kit constitution is an unratified template. Use [AGENTS.md](../../AGENTS.md), the [coding restrictions](../../MODORA_CODING_RESTRICTIONS.md), and the [domain and contract ADR](../../docs/decisions/0002-domain-ownership-and-contract-conventions.md) as the effective design gates.

| Gate | Before research | Post-design |
| --- | --- | --- |
| Layered DDD | Apply the [repository layer rules](../../AGENTS.md#mandatory-backend-layer-boundaries) and keep one application boundary for platform actions. | Pass. HTTP and worker entry points delegate to the application. Pure domain rules and concrete adapters have separate packages. |
| Platform and tenant access | No workspace context for registration. | Pass. JSON endpoints reject workspace and authorization headers and create no session. There is no identity resource read or workspace event. |
| Consistency and retries | Database constraints plus real PostgreSQL verification. | Pass. Unique email keys and row serialization protect issuance, replacement and completion. Delivery work is committed with its challenge. |
| Security and resource bounds | Shared limits, safe operational records, short transactions. | Pass. Redis admission, bounded leased worker, encrypted challenge, strict origin and redacted outcomes. |
| Existing data and test isolation | Preserve P0 baseline and test in disposable projects. | Pass. Additive migration, existing CI runner, separate local SMTP capture, bilingual and concurrency acceptance checks. |
| Roadmap dependency | P0 delivery exit check precedes shipping P1. | Open delivery prerequisite. Planning and task generation can proceed. [P0 evidence](../../docs/project-status.md#p004-ci-and-staging-evidence) |

## Project Structure

### Documentation

- [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [quickstart.md](quickstart.md)
- [Browser and platform API contract](contracts/registration.md)
- [Implementation tasks](tasks.md)

### Source Code

Planned paths unless they are already part of the runtime.

```text
apps/identity/
├── apps.py
├── models.py
├── migrations/0001_initial.py
├── domain/
│   └── policies.py
├── application/
│   ├── ports.py
│   ├── services.py
│   └── delivery.py
├── infrastructure/
│   ├── credentials.py
│   ├── rate_limits.py
│   ├── mail.py
│   └── queue.py
├── bootstrap.py
├── tasks.py
├── api/{urls,views,serializers}.py
└── tests/{test_contract,test_registration,test_delivery,test_concurrency,test_rate_limits}.py
frontend/
├── src/registration/{RegistrationPage.tsx,api.ts}
├── src/{App.tsx,styles.css,i18n/}
├── tests/registration.spec.ts
└── vite.config.ts
modora/{settings,urls}.py
Dockerfile
compose.yaml
compose.registration.yaml
.env.example
deploy/staging/nginx.conf
scripts/{verify-backend.sh,exercise-backend.py,verify-staging-local.py,staging.py}
tests/test_migration_upgrade.py
```

**Structure decision** Keep the existing Django user as credential storage and keep registration within the identity capability. Reuse the shell's locale and layout. Keep the mail sink in a standalone opt-in local override.

### Identity Layer Boundaries

| Location | Responsibility |
| --- | --- |
| `domain/policies.py` | Pure rules for canonical email comparison, password normalization and length, and verification eligibility and expiry. |
| `application/services.py` | Request, resend, and completion. Apply domain policy, invoke shared admission and credential interfaces, coordinate the ORM and transactions, and return transport-neutral outcomes. |
| `application/delivery.py` | Decide when to claim, suppress, retry, or clean up delivery work. Coordinate the ORM and call the mail interface outside the transaction. |
| `application/ports.py` | Small interfaces for framework credential and code operations, rate limiting, mail delivery, and job publishing. |
| `models.py` and `migrations/` | Django mappings, constraints and indexes. The application layer uses them directly. |
| `infrastructure/` | Implement Django address and password validators and hashers, code generation and protection, Redis admission, localized SMTP delivery, and Celery publishing. Return application-level results or adapter failures. |
| `bootstrap.py` | Bind configured adapters to application use cases. |
| `api/` and `tasks.py` | Translate incoming HTTP requests or job arguments and delegate to configured application use cases. Stable application outcomes are mapped to HTTP responses only in the API. |

The API and task handlers call the application through the module's wiring. They never directly import models, domain rules, or concrete Redis, SMTP, credential, or queue adapters. The domain stays framework-independent. The application uses the ORM and application-owned interfaces. The wiring is the only module that pairs those interfaces with the concrete providers.

## Implementation Sequence

1. Review baseline gates, reserve the additive migrations, configure mail and origin policy, and wire the API through the existing runtime.
2. Implement the verified account path with secure defaults in place from the first usable endpoint. Include localized email, the browser flow, and no session or tenant effects.
3. Add explicit resend, address correction, expiry, and recoverable delivery paths.
4. Exercise account-state privacy, persisted uniqueness, concurrency, retry invariants and multi-process limits with real dependencies.
5. Run existing quality gates, the disposable runtime checks, and the real mailbox browser walkthrough. Record evidence in the ledger. Keep P0 hosted acceptance and canonical staging approval as external delivery prerequisites.

## Acceptance Coverage

| Outcome | Verification |
| --- | --- |
| SC-001 | Playwright checks the four language and viewport combinations. Live Mailpit walkthrough repeats all four with the real worker and API, and confirms one account, no session and no workspace. |
| SC-002 | Service and API checks cover expiry at the deadline, incorrect, superseded and consumed codes, password correction, email correction, resend cooldown, failed acceptance and delivery retries. |
| SC-003 | PostgreSQL tests race duplicate completions and resend against completion. API tests compare new, pending and existing account acknowledgements and confirm existing credentials and verification state are untouched. |
| SC-004 | Independent Redis clients prove shared budgets and failure behavior. Browser, proxy and backend tests inspect safe responses and operational fields and confirm workspace credentials grant no access. The implementation review also checks imports across the four layers. |
