# Modora Architecture Overview

> Local project references (kept outside Git): `Modora_Platform_Blueprint_AR.pdf`, `BUSINESS_EXAMPLES.md`, and `MODORA_CODING_RESTRICTIONS.md`.

See the [domain model](domain-model.md), [contract conventions](contract-conventions.md), and [ADR 0002](decisions/0002-domain-ownership-and-contract-conventions.md).

## Architectural Style

**Modular Monolith** organized by business capability. Each backend module follows layered Domain-Driven Design. Separate services are introduced only when operational evidence justifies it.

## Planned Repository Layout

```text
apps/
  identity/       # Users, authentication, sessions, MFA, revocation
  workspaces/     # Workspaces (max 1 owned/user), branches, departments, memberships, RBAC, entitlements
  catalog/        # Professional profiles, locations, services, providers, schedules, resources
  booking/        # Exclusive-resource appointments & finite-capacity departures/sessions
  customers/      # Tenant-scoped contacts, identity & repeat policies
  billing/        # Invoices, dues, credits, platform subscriptions
  payments/       # PaymentService, PaymentReference, PaymentGateway contract, gateways/ (XCash, Easy Cash)
  integrations/   # API credentials, webhook endpoints, events, webhook deliveries
  crm/            # Leads, deals, pipeline, follow-ups
  orders/         # Digital menu & orders
  legal/          # Cases, private documents, tasks
frontend/         # React + TypeScript + Vite + React Query (AR/EN, RTL/LTR) — consumes the same /v1 API as external clients
docs/             # Architecture, ADRs, development guide, project status
  domain-model.md               # Glossary, ownership map, ERD, lifecycles, solo clinic trace
  contract-conventions.md       # Operation and event/webhook delivery conventions
  decisions/0002-domain-ownership-and-contract-conventions.md  # ADR: domain ownership, contract conventions, integrations module
```

## Layer Responsibilities

| Layer | Owns | Allowed dependencies |
| --- | --- | --- |
| API (`api/`) | HTTP authentication and transport checks, request and response shapes, error mapping | Application use cases and selectors. May obtain configured use cases from module wiring. |
| Application (`application/`) | Use-case coordination, authorization, transactions, scoped reads and interfaces for external operations | Domain rules, the module's Django models, and public application interfaces of other modules. |
| Domain (`domain/`) | Business vocabulary, rules, invariants and state transitions | Python standard library and code in its own domain. |
| Infrastructure (`infrastructure/`, `gateways/` or existing adapters) | SMTP, Redis, provider SDKs and clients, cryptographic storage, broker calls and adapter failure translation | Application interfaces, framework and provider libraries. |
| Django persistence (`models.py`, `migrations/`) | ORM mappings, database constraints, indexes and schema history | Django ORM. Models may reuse constants and pure rules from their domain. |
| Module wiring (`bootstrap.py` when needed) | Binding concrete adapters to configured application use cases | The application and its concrete adapters. |

HTTP handlers, Celery tasks, admin actions and management commands delegate to the application layer. The application layer owns use-case ordering and translates adapter failures into transport-neutral outcomes. API views and serializers never access models, domain policies or concrete adapters directly. Use another module's public application interface to cross an ownership boundary.

Keep model files and migrations at the Django app root. Use the ORM directly in use cases and in `application/selectors.py` when reusable reads are needed. Apply scope and authority checks at the application boundary so they hold for every caller. Keep external I/O outside database transactions and keep layers small by adding files and interfaces as needed.

For P1.01, the registration rules live in `domain/`, the account and verification workflows in `application/`, and the SMTP, Redis, broker and credential adapters in `infrastructure/`. The [identity plan](../specs/005-account-registration/plan.md#identity-layer-boundaries) gives the concrete file layout.

## Key Invariants

- **Tenancy:** `Workspace -> Branch -> Department`; every tenant-owned record and query is scoped server-side.
- **Booking:** Half-open `[start, end)` intervals for exclusive resources; atomic capacity tracking for finite departures/sessions; active holds participate in conflict checks.
- **Payments:** Billing and payments are separate; provider SDKs live only in adapters (`XCashAdapter`, `EasyCashAdapter`); webhook authenticity, merchant, reference, amount, currency, and transitions are verified before updating state.
- **Idempotency:** Durable tenant/caller/operation-scoped keys with canonical request fingerprints.
- **Sessions & Rate Limiting:** Server-side idle (15m default) + absolute (8h default) expiry and shared Redis-backed rate limits.
