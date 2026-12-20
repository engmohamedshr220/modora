# Modora Architecture Overview

> Source of truth: [Modora_Platform_Blueprint_AR.pdf](../Modora_Platform_Blueprint_AR.pdf), [BUSINESS_EXAMPLES.md](../BUSINESS_EXAMPLES.md), and [MODORA_CODING_RESTRICTIONS.md](../MODORA_CODING_RESTRICTIONS.md).

## Architectural Style

**Modular Monolith** with strict domain boundaries. Separate services are introduced only when operational evidence justifies it.

## Planned Repository Layout

```text
apps/
  identity/       # Users, authentication, sessions, MFA, revocation
  workspaces/     # Workspaces (max 1 owned/user), branches, departments, memberships, RBAC, entitlements
  catalog/        # Services, schedules, exceptions, resources, industry onboarding templates
  booking/        # Exclusive-resource appointments & finite-capacity departures/sessions
  customers/      # Tenant-scoped contacts, identity & repeat policies
  crm/            # Leads, deals, pipeline, follow-ups
  payments/       # PaymentService, PaymentReference, PaymentGateway contract, gateways/ (XCash, Easy Cash)
  billing/        # Invoices, dues, credits, platform subscriptions
  orders/         # Digital menu & orders
  legal/          # Cases, private documents, tasks
frontend/         # React + TypeScript + Vite + React Query (AR/EN, RTL/LTR)
docs/             # Architecture, ADRs, development guide, project status
```

## Layer Responsibilities

| Layer | Owns | Prohibited |
| --- | --- | --- |
| API (`api/`) | Auth/authz, input/output shape validation, service calls, error mapping | Business orchestration, direct critical mutations |
| Services (`services.py`) | Use-case coordination, `transaction.atomic()`, policy calls, service-level authz | HTTP request/response coupling, gateway branching |
| Domain / Models (`models.py`) | Business vocabulary, constraints, invariants, valid transitions | External HTTP calls, hidden save-hook orchestration |
| Selectors (`selectors.py`) | Scoped read queries and ORM optimization | Business mutations, side effects |
| Infrastructure (`gateways/`, clients) | External provider adapters, signature verification, resource cleanup | Business decisions, importing API views |

## Key Invariants

- **Tenancy:** `Workspace -> Branch -> Department`; every tenant-owned record and query is scoped server-side.
- **Booking:** Half-open `[start, end)` intervals for exclusive resources; atomic capacity tracking for finite departures/sessions; active holds participate in conflict checks.
- **Payments:** Billing and payments are separate; provider SDKs live only in adapters (`XCashAdapter`, `EasyCashAdapter`); webhook authenticity, merchant, reference, amount, currency, and transitions are verified before updating state.
- **Idempotency:** Durable tenant/caller/operation-scoped keys with canonical request fingerprints.
- **Sessions & Rate Limiting:** Server-side idle (15m default) + absolute (8h default) expiry and shared Redis-backed rate limits.
