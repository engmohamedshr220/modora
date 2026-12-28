# AGENTS.md — Modora Development Instructions

Persistent instructions for AI coding agents (OpenAI Codex, Google Antigravity) working in this repository. Detailed procedures live in `.agents/skills/` and `docs/`.

## 1. Project Overview & Architecture

Modora is a **multi-tenant, modular business platform** (Arabic/English, RTL/LTR) built as a **Modular Monolith**.

- Authoritative specs: `BUSINESS_EXAMPLES.md`, `MODORA_CODING_RESTRICTIONS.md`, `Modora_Platform_Blueprint_AR.pdf`.
- Planned layout (scaffold only when requested):
  - `apps/<domain>/`: separate `domain/`, `application/`, `infrastructure/`, and `api/` packages as described below.
  - Core domains: `identity`, `workspaces`, `catalog`, `booking`, `customers`, `crm`, `payments` (with `gateways/`), `billing`, `orders`, `legal`.
  - `frontend/`: React + TypeScript + Vite + React Query (AR/EN, RTL/LTR).
  - `docs/`: `architecture.md`, `decisions/`, `development.md`, `project-status.md`.

### Mandatory backend layer boundaries

Apply layered Domain-Driven Design to every new backend capability. Read [Layer Responsibilities](docs/architecture.md#layer-responsibilities) before planning, implementing, or reviewing backend changes, including `speckit-implement`.

- **Domain** (`domain/`) owns business rules, invariants, and state transitions. Keep it independent of Django, DRF, Celery, databases, and external providers.
- **Application** (`application/`) owns use cases, authorization, transactions, and scoped reads. It calls domain rules and uses the module's Django models directly where suitable. Define small application-owned interfaces for external operations that need adapters.
- **Infrastructure** (`infrastructure/` or an existing adapter package such as `gateways/`) owns provider SDKs and integrations such as SMTP, Redis, and cryptographic storage. Bind concrete adapters to application interfaces in module wiring such as `bootstrap.py`. Keep business decisions and HTTP handling in their respective layers.
- **API** (`api/`) translates HTTP input and output, authenticates callers, invokes application use cases or reads, and maps application errors to API responses. Views and serializers must never import domain, ORM models, or infrastructure adapters directly.
- **Other entry points** (`tasks.py`, admin actions, and commands) delegate to the same application use cases. Keep Django model declarations and migrations at the app root for discovery. Keep database constraints there and use direct ORM access from the application layer. Create only the packages and interfaces needed by the feature.

## 2. Technology Stack

- **Backend:** Python 3.12, Django, Django REST Framework, PostgreSQL, Redis, Celery/Beat.
- **Frontend:** React, TypeScript, Vite, React Query.
- **Infrastructure:** Docker, Docker Compose, Nginx, GitHub Actions.
- **AI / Quality Tooling:** `rtk`, `code-review-graph`, `rg`, `fd`, `jq`, `ruff`, `pytest`, `playwright`, `pre-commit`, `gitleaks`, `hadolint`, `shellcheck`, `pip-audit`.

## 3. Essential Commands

- Quality gates: `pre-commit run --all-files`
- Python lint / format: `ruff check .` | `ruff format --check .`
- Tests: `rtk pytest` (use unfiltered `pytest` when debugging failures)
- Secrets / infra: `gitleaks detect --no-git --source . --redact` | `shellcheck <script>` | `hadolint <Dockerfile>` | `pip-audit`
- Search: `rg <pattern>` (respects `.rgignore`) | `fd <name>` | `jq <filter>`

## 4. Mandatory Engineering Principles

1. Prefer simple and maintainable solutions.
2. Avoid over-engineering and speculative infrastructure.
3. Apply the mandatory backend layer boundaries above.
4. Use another module's application interface to preserve its invariants and data ownership.
5. Never place business logic directly inside API views or serializers.
6. Use meaningful, concise function names (`snake_case` in Python).
7. Each function must have a clearly defined, cohesive responsibility.
8. Bound memory usage and resource consumption (paginate, stream/batch, pass IDs to workers).
9. Prevent N+1 queries (`select_related`, `prefetch_related`, DB-side filtering/aggregation, query-count tests).
10. Protect against race conditions and conflicting operations using PostgreSQL constraints, locking, or conditional atomic updates.
11. Make critical operations idempotent with tenant-scoped durable idempotency keys and request fingerprints.
12. Keep transaction boundaries short; never hold DB locks during external HTTP calls or email.
13. Support interchangeable payment gateway adapters (`PaymentService` -> `PaymentReference` -> `PaymentGateway` -> `XCashAdapter`/`EasyCashAdapter`).
14. Enforce secure server-side session management (idle + absolute expiry, rotation, revocation).
15. Apply shared server-side rate limiting (e.g., Redis) for abuse-sensitive and expensive endpoints.
16. Never introduce unnecessary abstractions, generic base layers, or premature microservices.
17. Validate changes through automated tests (real PostgreSQL `TransactionTestCase` for locking/concurrency).
18. Never assume code is correct without running verification and citing evidence.
19. Preserve existing functionality and customer data unless a change is explicitly requested.
20. Use the smallest relevant context necessary to complete a task.

## 5. Security & Multi-Tenancy Constraints

- Scope every tenant-owned query, selector, cache key, task, and media access to the authorized workspace (and branch/department when applicable).
- Enforce RBAC and module entitlements on the backend; UI visibility is never authorization.
- Never commit or log secrets, API keys, tokens, session cookies, passwords, or raw card data.
- Never connect to production databases or deploy without explicit user authorization.
- Payment and booking states are separate; a redirect or pending checkout is not proof of payment.

## 6. Token & Context Optimization

- Prefer `rtk` for verbose CLI commands (`rtk git status`, `rtk git diff`, `rtk pytest`).
- Prefer `rg`, `fd`, and `jq` for targeted lookups instead of reading whole files or scanning the entire repo.
- Use `code-review-graph` MCP for impact analysis, dependency tracing, and review once application code exists.
- Inspect Git diffs instead of repeatedly reading unchanged files.
- Always retrieve complete, unfiltered output when debugging errors or verifying correctness.
- Load detailed docs and skill `references/` only on demand.

## 7. Git & Multi-Agent Workflow

- Default branch: `main`. Use feature branches and concise, conventional commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`).
- Group related completed specs into one feature branch, such as `feat/auth` or `feat/workspaces`. Do not create a branch for each spec. Keep spec IDs in documentation and commits when useful.
- Completed planning, documentation, and scaffolding work may be proposed for commit after its acceptance checks pass. Commit only with explicit user approval. Product feature commits require end-to-end implementation and passing acceptance checks.
- Use one agent for simple tasks. Spawn subagents only for independent or specialized workloads.
- For parallel implementation: use separate Git worktrees/branches, define explicit file ownership, prevent concurrent edits to the same files, and run integration tests before merging.
- Hooks must never auto-push, deploy, delete files, or run destructive DB commands.

## 8. Selecting & Invoking Agent Skills

Load only the skill(s) relevant to the current task:

- **Project skills (`.agents/skills/`):**
  - `token-optimization` — compact CLI output, targeted search, code graph workflow.
  - `modora-architecture` — modular monolith boundaries, DDD, simplicity.
  - `django-drf-backend` — Django/DRF views/serializers, Celery/Redis tasks, migrations.
  - `booking-concurrency-idempotency` — exclusive/capacity booking, race prevention, customer policy, idempotency.
  - `payment-gateway-abstraction` — Strategy + Adapter payments, XCash/Easy Cash, webhooks.
  - `multi-tenancy-security` — tenant isolation, RBAC, entitlements, sessions, rate limiting, OWASP.
  - `postgres-performance` — N+1 prevention, indexes, `EXPLAIN ANALYZE`, bounded memory.
  - `modora-testing-qa` — 18 mandatory scenarios, PostgreSQL concurrency tests, Playwright E2E.
  - `devops-deployment` — Docker, Compose, Nginx, GitHub Actions, backups, zero-downtime.
  - `multi-agent-git-workflow` — worktrees, PR reviews, context compression, `docs/` memory.
- **Reuse global skills (`~/.agents/skills/`)** when applicable: `api-design-principles`, `architecture-decision-records`, `code-review-excellence`, `frontend-design`, `vercel-react-best-practices`, `vercel-composition-patterns`, `fixing-accessibility`, `web-design-guidelines`.

### Spec Kit task handoff

Write future `tasks.md` files so an implementing agent with low reasoning effort can follow them in order without inferring missing decisions.

- Keep sequential task IDs in execution order and group work by user story. Name exact prerequisite task IDs and blocking phase checkpoints. Mark `[P]` only for tasks that can run independently in different files after their prerequisites.
- Give each task one cohesive outcome, exact repository-relative file paths, and the contract, rule or state change it implements. Break broad work such as implementing authentication into ordered tasks with explicit behavior, boundary cases and expected error outcomes where applicable.
- Give each task a concrete completion check. Use an existing test command or a precisely described expected result. Provide runnable commands at each verification checkpoint and tie them to the applicable acceptance criteria.
- Resolve implementation decisions in the plan, data model and contracts before generating tasks. Reference the relevant sections from the tasks so the implementing agent can look up exact inputs, outputs and invariants.

## Current Spec Kit Plan

- `004-ci-isolated-staging` plans GitHub Actions CI, per-run Compose database isolation, and a private Nginx staging shell. The operator uses GitHub CLI to read CI run evidence. See `specs/004-ci-isolated-staging/plan.md`.

- `005-account-registration` plans P1.01 signed-out bilingual registration, a unique platform identity, and transactional email verification. See `specs/005-account-registration/plan.md` and `specs/005-account-registration/tasks.md`.

- `006-account-sessions` plans P1.02 bilingual sign-in, server-side expiry and session revocation. See `specs/006-account-sessions/plan.md` and follow the execution order in `specs/006-account-sessions/tasks.md`.

- `007-account-recovery` plans P1.03 bilingual password reset, account-scoped session revocation and private reset email. See `specs/007-account-recovery/plan.md` and follow the execution order in `specs/007-account-recovery/tasks.md`.

- `008-workspace-provisioning` plans P1.04 browser-based creation of one owned workspace with an active owner membership, durable retries, and a transactional creation event. See `specs/008-workspace-provisioning/plan.md` and follow the execution order in `specs/008-workspace-provisioning/tasks.md`.

- `009-workspace-settings` plans P1.05 owner-only management of workspace language, currency and time zone, with stale-edit protection and transactional update events. See `specs/009-workspace-settings/plan.md` and follow the execution order in `specs/009-workspace-settings/tasks.md`.

- `010-membership-permissions` plans P1.06 workspace membership and role permission resolution for owned discovery and settings. See `specs/010-membership-permissions/plan.md` and follow the execution order in `specs/010-membership-permissions/tasks.md`.

- `011-module-entitlements` plans P1.07 workspace module access checks and transaction-bound Service Catalog limits. See `specs/011-module-entitlements/plan.md` and follow the execution order in `specs/011-module-entitlements/tasks.md`.

- `012-scoped-audit-history` plans P1.08 private, transactional audit capture for workspace creation and settings changes. See `specs/012-scoped-audit-history/plan.md` and follow the execution order in `specs/012-scoped-audit-history/tasks.md`.

- `013-workspace-credentials` plans P2.01 scoped credential issuance, self-inspection, rotation and revocation. See `specs/013-workspace-credentials/plan.md` and follow the execution order in `specs/013-workspace-credentials/tasks.md`.

- `021-professional-profile` implements P3.01 workspace professional profile management (`apps/catalog`). See `specs/021-professional-profile/plan.md` and `specs/021-professional-profile/tasks.md`.
- `022-service-locations` implements P3.02 physical and virtual service locations. See `specs/022-service-locations/plan.md` and `specs/022-service-locations/tasks.md`.
- `023-catalog-services` implements P3.03 catalog services with `service_catalog` unit-limit enforcement. See `specs/023-catalog-services/plan.md` and `specs/023-catalog-services/tasks.md`.
- `024-provider-assignments` implements P3.04 providers and `(provider, service, location)` assignments. See `specs/024-provider-assignments/plan.md` and `specs/024-provider-assignments/tasks.md`.
- `025-scoped-customers` implements P3.05 scoped customers and identity policy (`apps/customers`). See `specs/025-scoped-customers/plan.md` and `specs/025-scoped-customers/tasks.md`.
- `026-workspace-onboarding` implements P3.06 onboarding draft save/resume and atomic confirmation. See `specs/026-workspace-onboarding/plan.md` and `specs/026-workspace-onboarding/tasks.md`.
- `027-public-profile-publishing` implements P3.07 profile preview, publish/unpublish, unauthenticated public profile, and P3 Exit Check. See `specs/027-public-profile-publishing/plan.md` and `specs/027-public-profile-publishing/tasks.md`.

- `028-provider-weekly-hours` implements P4.01 recurring hours and the appointment booking entitlement. See `specs/028-provider-weekly-hours/plan.md` and `specs/028-provider-weekly-hours/tasks.md`.
- `029-schedule-exceptions` implements P4.02 recurring breaks, location holidays, and provider-date overrides. See `specs/029-schedule-exceptions/plan.md` and `specs/029-schedule-exceptions/tasks.md`.
- `030-appointment-policies` implements P4.03 booking policy and service buffer overrides. See `specs/030-appointment-policies/plan.md` and `specs/030-appointment-policies/tasks.md`.
- `031-location-availability` implements P4.04 location-time availability and appointment occupancy reads. See `specs/031-location-availability/plan.md` and `specs/031-location-availability/tasks.md`.
- `032-atomic-appointment-reservation` implements P4.05 atomic reservation, authorized detail, and durable retries. See `specs/032-atomic-appointment-reservation/plan.md` and `specs/032-atomic-appointment-reservation/tasks.md`.
- `033-dashboard-appointment-entry` implements P4.06 dashboard reservation, scoped customer selection, and live UI/API contention. See `specs/033-dashboard-appointment-entry/plan.md` and `specs/033-dashboard-appointment-entry/tasks.md`.
- `034-public-appointment-booking` implements P4.07 public appointment booking under the workspace identity policy, approval deadlines, and guest management proof. See `specs/034-public-appointment-booking/plan.md` and `specs/034-public-appointment-booking/tasks.md`.
- `035-appointment-decisions` implements P4.08 operator confirmation and decline of eligible pending appointment requests and paginated listing. See `specs/035-appointment-decisions/plan.md` and `specs/035-appointment-decisions/tasks.md`.
- `036-appointment-rescheduling` implements P4.09 atomic in-place private and public rescheduling without losing the original slot on failure. See `specs/036-appointment-rescheduling/plan.md` and `specs/036-appointment-rescheduling/tasks.md`.
- `037-appointment-cancellations` implements P4.10 one-time private and public cancellation releasing availability once. See `specs/037-appointment-cancellations/plan.md` and `specs/037-appointment-cancellations/tasks.md`.
- `038-appointment-outcomes` implements P4.11 operator check-in, completion, and no-show outcome transitions. See `specs/038-appointment-outcomes/plan.md` and `specs/038-appointment-outcomes/tasks.md`.
- `039-appointment-calendar` implements P4.12 chronological appointment calendar and bounded filtered booking history with N+1 prevention. See `specs/039-appointment-calendar/plan.md` and `specs/039-appointment-calendar/tasks.md`.
- `040-appointment-notifications` implements P4.13 transactional bilingual appointment email notifications, lock-free Celery delivery, and privacy-safe delivery history. See `specs/040-appointment-notifications/plan.md` and `specs/040-appointment-notifications/tasks.md`.
- `049-staff-invitations-revocation` implements P6.01 staff invitations (`receptionist`/`provider`), lock-free bilingual invitation email delivery, verified-account acceptance, and immediate owner-protected membership revocation. See `specs/049-staff-invitations-revocation/plan.md` and `specs/049-staff-invitations-revocation/tasks.md`.
- `050-branch-department-scoping` implements P6.02 workspace `Branch` and `Department` management, optional branch/department role scoping on memberships, invitations, and locations, and fail-closed `ActorScope` enforcement across operational reads and writes. See `specs/050-branch-department-scoping/plan.md` and `specs/050-branch-department-scoping/tasks.md`.
- `051-multi-location-schedule-coordination` implements P6.03 multi-location schedule coordination (`GET /v1/schedule_coordination`), opaque cross-location/cross-tenant busy blocks, shared-provider conflict prevention via leaf PostgreSQL advisory locks, and the P6 Exit Check suite. See `specs/051-multi-location-schedule-coordination/plan.md` and `specs/051-multi-location-schedule-coordination/tasks.md`.
- `052-bookable-resources` implements P7.01 `BookableResource` registry (`apps/catalog`), `resource_management` entitlement, explicit `active`/`inactive`/`archived` lifecycle, location + fail-closed `ActorScope` enforcement, PII-free `resource.*` events/audit, and bilingual `WorkspaceResources` UI. See `specs/052-bookable-resources/plan.md` and `specs/052-bookable-resources/tasks.md`.
- `053-exclusive-resource-reservations` implements P7.02 atomic exclusive reservation of rooms, courts, or equipment alongside required providers (`apps/booking`), multi-resource `[start, end)` occupancy & conflict prevention, resource-aware availability/rescheduling/cancellation/calendar, and the P7 Exit Check venue workflow. See `specs/053-exclusive-resource-reservations/plan.md` and `specs/053-exclusive-resource-reservations/tasks.md`.
- `054-capacity-occurrences` implements P8.01 finite-capacity `Occurrence` management (`apps/booking`), `capacity_booking` entitlement, `capacity:read`/`capacity:write` scopes (widened `scope_mask`), read-only `apps/catalog/application/capacity_offerings.py` O(1) DTO selectors, `scheduled`/`closed`/`cancelled` lifecycle, PII-free `occurrence.*` events/audit, and bilingual `WorkspaceOccurrences` UI. See `specs/054-capacity-occurrences/plan.md` and `specs/054-capacity-occurrences/tasks.md`.
- `055-capacity-holds` implements P8.02 atomic `CapacityBooking` expiring seat holds (`apps/booking`), `Occurrence` row-locked conditional capacity increments with TTL clamping (`hold_expires_at <= occurrence.starts_at`), mandatory caller-scoped `Idempotency-Key`, strict-DDD `apps/customers/application/capacity_customers.py` O(1) selectors, `capacity_booking.held` outbox/audit, and bilingual `WorkspaceCapacityHolds` UI. See `specs/055-capacity-holds/plan.md` and `specs/055-capacity-holds/tasks.md`.
- `056-capacity-hold-lifecycle` implements P8.03 atomic `confirm`/`cancel`, zero-cycle `capacity_expiry.py` (lazy per-occurrence expiry + 30s Celery Beat `booking.sweep_expired_capacity_holds`), global deadlock-free `Workspace -> ... -> Occurrence -> CapacityBooking` lock order, `capacity_booking.{confirmed,cancelled,expired}` events/audit, Confirm/Release/`<dialog>` Cancel UI, and the P8 Exit Check Event / Training Session suite. See `specs/056-capacity-hold-lifecycle/plan.md` and `specs/056-capacity-hold-lifecycle/tasks.md`.
- `057-lead-capture` implements P9.01 workspace-scoped lead capture, browse/edit and assignment (`apps/crm`), the `crm` entitlement, session/Bearer APIs, transactional lead events/audit, durable caller-scoped retries, and bilingual `WorkspaceLeads` UI. Backend, frontend and private local staging gates passed; see `specs/057-lead-capture/plan.md`, `specs/057-lead-capture/tasks.md`, and `specs/057-lead-capture/verification.md`.
- 058-deal-pipeline implements P9.02 one-deal-per-lead conversion, workspace-specific revisioned bilingual pipeline stages, stage movements, scoped deal activity, explicit deal permissions, and transactional audit/events. See specs/058-deal-pipeline/plan.md and specs/058-deal-pipeline/tasks.md.
- `059-sales-follow-ups` implements P9.03 deal-linked assigned work, a signed-cursor queue and Deal history, provider-own completion, UTC due instants with workspace-zone entry, current assignee eligibility, idempotent conditional updates, and transactional CRM activity/audit/events. Backend/frontend gates, nine disposable staging browser checks, and independent Sol review passed; see `specs/059-sales-follow-ups/spec.md`, `plan.md`, `tasks.md`, and `verification.md`.
- `064-menu-items-availability` implements P11.01 `MenuItem` CRUD, availability & publish/unpublish/archive lifecycle (`apps/orders`), `orders` entitlement, `PositiveBigIntegerField` `scope_mask` (`2^30..2^33`, `integrations/0020`), dual-channel + unauthenticated public menu reads, and bilingual `WorkspaceMenu` / `PublicMenuOrder` UI. See `specs/064-menu-items-availability/{spec,plan,tasks}.md`.
- `065-order-submission-snapshots` implements P11.02 `OrderSequence`/`Order`/`OrderLineItem` immutable integer minor-unit snapshots, deadlock-free lock ordering, mandatory caller-scoped `Idempotency-Key`, SHA-256-only `public_status_token_digest` verified via `hmac.compare_digest`, and the P11 Exit Check menu-to-order workflow. See `specs/065-order-submission-snapshots/{spec,plan,tasks}.md`.
- `066-order-processing-completion` implements P11.03 order lifecycle transitions (`submitted -> confirmed -> preparing -> ready -> completed` & pre-completion `cancelled`), O(1) batched `GET /v1/orders` with signed cursor pagination, `ETag`/`If-Match`, PII-free `order.*` outbox/audit, and bilingual `WorkspaceOrders` UI. See `specs/066-order-processing-completion/{spec,plan,tasks}.md`.
- `067-cases-and-parties` implements P12.01 `CaseSequence`/`Case`/`CaseParty` (`apps/legal`), `legal` entitlement & `legal_{cases,documents,tasks}:{read,write}` RBAC (`workspaces/0018`), `bigint` scopes `2^34..2^39` (`integrations/0021`), fail-closed `ActorScope`, and bilingual `WorkspaceCases` UI. See `specs/067-cases-and-parties/{spec,plan,tasks}.md`.
- `068-private-documents` implements P12.02 `CaseDocument`/`CaseDocumentAccess`, hardened `LocalPrivateDocumentStorage` (`O_NOFOLLOW`/atomic `0o600`), lock-free `multipart/form-data` upload (max 5 MiB) w/ orphan cleanup, fail-closed `restricted` access denying API credentials, download headers (`attachment`, `nosniff`, `private, no-store`), minimal PII-free events/audit, and `WorkspaceCaseDocuments` UI. See `specs/068-private-documents/{spec,plan,tasks}.md`.
- `069-case-tasks-deadlines` implements P12.03 `CaseTask`, URL-safe base64url signed cursor deadline queue, O(1) `select_related("case")`, task lifecycle transitions, `WorkspaceCaseTasks` UI, and the P12 Exit Check suite. See `specs/069-case-tasks-deadlines/{spec,plan,tasks}.md`.
- `070-department-provider-assignments` implements P13.01 many-to-many `DepartmentProviderAssignment` (`apps/catalog`) with single-primary DB invariant, dual-channel `/v1/department_provider_assignments` (`catalog:read`/`catalog:write`), fail-closed `ActorScope` & `branch_id`/`department_id` filters on `/v1/providers` and `/v1/provider_assignments`, transactional PII-free `assignment.changed` outbox/audit, and bilingual `WorkspaceProviders` department assignment UI. See `specs/070-department-provider-assignments/{spec,plan,tasks}.md`.
- `071-cross-workspace-free-busy` implements P13.02 bilateral `FreeBusyGrant` (`apps/booking`, `pending -> active -> revoked` + fail-closed expiry), deadlock-free single-workspace locking, privacy-hardened `GET /v1/cross_workspace_free_busy` returning strictly 3-key opaque busy UTC intervals in O(1) queries with zero grantor metadata, PII-free `free_busy_grant.*` outbox/audit, and bilingual `WorkspaceFreeBusySharing` UI. See `specs/071-cross-workspace-free-busy/{spec,plan,tasks}.md`.
- `072-rooms-transfers-waitlists` implements P13.03 room coordination, appointment transfers, operational waitlists, bilingual UI, and the locally verified P13 Exit Check; see `specs/072-rooms-transfers-waitlists/{spec,plan,tasks}.md`.

## Active Technologies

- `cryptography` is planned for protecting pending registration codes in P1.01.

## Recent Changes

- `008-workspace-provisioning` adds the P1.04 specification, plan, contracts and dependency-ordered tasks.

- `007-account-recovery` adds the P1.03 specification, plan and dependency-ordered tasks using the existing stack.
- `006-account-sessions` adds the P1.02 specification, plan and dependency-ordered tasks using the existing stack.
- `005-account-registration` adds the registration plan and implementation tasks.
