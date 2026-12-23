# Phase 0 Research: Domain Vocabulary and Ownership Boundaries (P0.01)

**Feature**: `001-domain-foundation` | **Date**: 2026-12-21 | **Plan**: [plan.md](./plan.md)

Each item records the decision, why it was chosen, and what was rejected. Items marked **Deferred** are deliberately left to the named feature (FR-011) and are listed again in [Open decisions](#open-decisions-for-later-features).

## R0. Source of governance gates

- **Decision**: Evaluate the Constitution Check against `AGENTS.md` §4–§5 and `MODORA_CODING_RESTRICTIONS.md`. `.specify/memory/constitution.md` is still the unfilled template.
- **Rationale**: `docs/architecture.md` names these documents as the source of truth. They already contain the mandatory engineering principles, so the gate can be evaluated without inventing a constitution.
- **Alternatives considered**: Block planning until a constitution is ratified. Rejected because the outputs are documentation only and the principles already exist in binding form. Follow-up: run `/speckit.constitution` before P0.02 planning so code features gate against a ratified file.

## R1. Location of durable deliverables

- **Decision**: Implementation publishes two durable documents and one ADR: `docs/domain-model.md` (glossary, ownership map, ERD, lifecycles), `docs/contract-conventions.md` (operations and events), and `docs/decisions/0002-domain-ownership-and-contract-conventions.md`. The files in `specs/001-domain-foundation/` are working drafts.
- **Rationale**: `specs/` is ignored (`.gitignore:53`) and is only tracked by force-adding. `docs/` is the project's memory, and the roadmap and architecture documents link to it.
- **Alternatives considered**: Keep the deliverables in `specs/` only. Rejected because the path is ignored and hard to find. One document per concept was rejected as fragmented for about 20 concepts.

## R2. Module ownership for concepts missing from the planned layout

- **Decision**:
  - `catalog` owns Location, Service, Provider, Provider Assignment, Schedule (including exceptions), Resource and Professional Profile.
  - `booking` owns Appointment, Occurrence (a departure or session inventory record), Capacity Booking and Participant.
  - A new **`integrations`** module owns API Credential, Webhook Endpoint, Event and Webhook Delivery.
  - Audit history ownership is **Deferred** to P1.08.
- **Rationale**: The catalog already owns services, schedules and resources (`docs/architecture.md`). Locations and providers are delivery facts used by scheduling. A published profile is a projection of catalog data. Booking owns the records it must lock (occurrence inventory). Developer access and event delivery are cross-cutting P2 capabilities that no domain module should own. Putting them in `workspaces` would mix tenant administration with delivery mechanics.
- **Alternatives considered**: A separate `profiles` app. Rejected for now and can be revisited if P3.07 grows. A generic `core`/`common` app for events. Rejected because AGENTS.md §4.16 forbids generic base layers. Placing outbox rows in every domain module was rejected because it duplicates delivery logic.

## R3. Provider identity versus membership

- **Decision**: A **Provider** is a workspace-scoped scheduling identity. It may optionally link to one active Membership in the same workspace. The solo owner is both the owner Membership and the first Provider.
- **Rationale**: Scheduling eligibility and system authority are different decisions. Some providers never sign in, such as a barber whose schedule a receptionist manages. A provider who works in another workspace gets a separate Provider record there. Linking schedules across workspaces requires an explicit shared schedule (P13.02).
- **Alternatives considered**: Provider = Membership. Rejected because it forces accounts on non-users and couples revoking access with keeping booking history. Provider = User. Rejected because it crosses the tenant boundary.

## R4. Location versus branch

- **Decision**: A **Location** is a place where services are delivered, physical or virtual. It is owned by `catalog` and required for appointments. A **Branch** is an optional organizational access scope owned by `workspaces`. A Location may reference at most one Branch for scoped access. A solo doctor with two clinics has two Locations and zero Branches.
- **Rationale**: `BUSINESS_EXAMPLES.md` §12 says a solo business must not be forced to create branches or departments. Virtual consultations need a location without a branch.
- **Alternatives considered**: Treat a branch and a location as the same thing. Rejected because it forces solo users to create organizational structure and breaks virtual locations.

## R5. Ownership and membership

- **Decision**: `Workspace.owner` references a User and is unique, which enforces at most one owned workspace per user. The owner also receives a Membership with the `owner` role, so permission resolution is uniform. Ownership changes only through an explicit, audited transfer, which is out of scope here.
- **Rationale**: A database uniqueness constraint enforces FR-006 under concurrent provisioning (P1.04). Joining other workspaces creates Memberships and never touches ownership.
- **Alternatives considered**: Derive ownership from the role on a Membership. Rejected because uniqueness across a role value is harder to constrain and easier to bypass.

## R6. Customer, participant, payer and platform user

- **Decision**: A **Customer** is a workspace-scoped record. It may optionally link to a platform User (an end customer with an account), but that link must never merge or share records across workspaces. An Appointment references one Customer, the booker. Modeling a separate beneficiary for appointments (for example, a parent booking for a child) is **Deferred** to P4. A Capacity Booking has one booking Customer and one or more **Participants**. The payer is recorded on the billing and payment records.
- **Rationale**: This follows restrictions §4: keep the paying customer separate from beneficiaries, never apply global uniqueness, and make matching policy configurable per workspace.
- **Alternatives considered**: A global customer identity. Rejected because it violates tenant isolation. Requiring participants on appointments now was rejected as speculative for the solo scenario.

## R7. Public identifiers

- **Decision**: Externally visible identifiers are opaque UUID strings. Contracts treat them as opaque, and clients must not parse them. Sequential identifiers are never exposed. If an identifier exists in another workspace, the response is the same as for a nonexistent identifier (404). The internal primary key strategy is finalized in P0.02.
- **Rationale**: Prevents cross-tenant enumeration and keeps the contract stable whatever the storage choice.
- **Alternatives considered**: Type-prefixed IDs (`apt_…`). Rejected because the resource type is already clear from the URL and the event `type`, so prefixes add parsing and validation code for little benefit.

## R8. Workspace context resolution

- **Decision**: Resolve workspace operations according to the channel:
  - API credential: bound to exactly one workspace; the workspace is implicit.
  - Dashboard session: the `Modora-Workspace: <workspace_id>` header names the workspace, and every workspace request revalidates it against an active Membership.
  - Public visitor: the workspace is resolved from a published profile under `/v1/public/…`.

  All channels use the same workspace services. Account registration and verification use the platform identity flow. P1.04 provisioning uses the authenticated user's session and platform eligibility checks without requiring an existing workspace or membership.
- **Rationale**: One set of routes and services for the UI and integrations satisfies the roadmap rule that every example must work through both. Revalidating per request handles stale memberships (restrictions §13).
- **Alternatives considered**: A workspace ID in every path (`/v1/workspaces/{id}/…`). Rejected because it duplicates information for credential-bound clients and contradicts `/v1/workspaces/current`. Storing the workspace on the session was rejected because it is hidden state that is hard to test.

## R9. Error format

- **Decision**: Use RFC 9457 Problem Details (`application/problem+json`) with a stable machine `code`, `request_id`, and an optional `errors[]` list for field validation. See the [published error categories](../../docs/contract-conventions.md#7-errors).
- **Rationale**: It is a standard, widely supported format. A stable `code` lets clients branch on errors without parsing text, and it allows bilingual messages.
- **Alternatives considered**: DRF's default `{"detail": …}`. Rejected because it has no stable codes and its shape varies.

## R10. Pagination

- **Decision**: All collections use cursor pagination with DRF `CursorPagination`. The default `limit` is 25 and the maximum is 100. Ordering is stable on (`created_at`, `id`) unless the endpoint declares another indexed order.
- **Rationale**: Memory stays bounded and results stay stable when rows are inserted (restrictions §1). It uses a built-in framework feature.
- **Alternatives considered**: Offset pagination. Rejected because deep pages get slower and inserts make results drift.

## R11. Data formats

- **Decision**:
  - Fields are `snake_case`.
  - Instants are RFC 3339 UTC strings ending in `Z`.
  - Wall-clock schedule times are `HH:MM` together with the location's IANA `time_zone`.
  - Dates use ISO 8601 `YYYY-MM-DD`.
  - Money is `{"amount": "300.00", "currency": "EGP"}`: a decimal string plus an ISO 4217 code.
  - Durations are integer `*_minutes`.
  - Localizable business text is an object keyed by language (`{"ar": "…", "en": "…"}`) with at least one value.
- **Rationale**: Decimal strings avoid float errors and work for three-decimal currencies used in the region (KWD, BHD). An explicit time zone is required for availability (P4.04).
- **Alternatives considered**: Integer minor units. Rejected for the contract because clients would need currency exponent tables. Storage precision is decided in the feature that first stores money.

## R12. Idempotency convention

- **Decision**: Critical creates and transitions require an `Idempotency-Key` header. Workspace operations use (workspace, caller, operation, key). Workspace provisioning uses (authenticated user, operation, key) in the platform scope so that retries resolve the same record after the workspace exists. The canonical request fingerprint is SHA-256 over the method, route and canonical JSON body.
  - Same key and same fingerprint: return the original status and body with `Idempotent-Replayed: true`.
  - Key still executing: `409 idempotency_in_progress`.
  - Same key with a different fingerprint: `409 idempotency_key_reused`.

  The retention period is **Deferred** to P2.03, with a minimum of 24 hours.
- **Rationale**: Directly implements restrictions §6.
- **Alternatives considered**: Deduplicating on payload alone. Rejected because it blocks legitimate repeat bookings (restrictions §4).

## R13. Event recording and delivery model

- **Decision**: Each business transition records one immutable Event row in the **same database transaction** (a transactional outbox). Several transitions may commit together with their respective events. A rollback persists none. After commit, a worker makes signed, unordered attempts for each eligible event and endpoint. Retries may exhaust without successful receipt. The event `id` is stable across retries and replays.
- **Rationale**: The roadmap requires rollback to emit nothing, retries to reuse the same event ID, and replay. Restrictions §5 allow an outbox where durable delivery is actually needed, and here it is.
- **Alternatives considered**: `transaction.on_commit` dispatch with no persisted record. Rejected because events are lost on crash and cannot be replayed. A message broker or event bus was rejected as unnecessary infrastructure (AGENTS.md §4.16).

## R14. Versioning and compatibility

- **Decision**: The API major version is in the URL (`/v1`). Additive changes (new optional fields, endpoints, event types or enum values documented as extensible) are non-breaking. Removing or renaming fields, changing types or meanings, or tightening validation requires a new major version or event version. Each event type has an integer `version`.
- **Rationale**: Simple and visible, and matches the roadmap's "version breaking changes".
- **Alternatives considered**: Version negotiation through headers or dates. Rejected as more machinery than needed before the first release.

## R15. Authority model

- **Decision**: One permission vocabulary, `<resource>:<action>` (for example `appointments:read`, `appointments:write`, plus named transitions such as `appointments:confirm` where a feature needs finer control), serves member roles and credential scopes alike. Effective authority = permission granted to the actor ∩ module entitlement of the workspace ∩ branch/department scope. Platform support access is a separate, audited actor class (P5.03).
- **Rationale**: A single vocabulary lets the same service-level check run for UI, API and tasks (restrictions §10).
- **Alternatives considered**: Separate role permissions and API scopes. Rejected because two vocabularies drift apart.

## R16. Clinical data boundary

- **Decision**: No entity has diagnosis, symptom, prescription or clinical fields. Any free-text note on Customer or Appointment is labeled administrative, is excluded from event payloads, and is off by default for the `private_clinic` template.
- **Rationale**: FR-010 and `BUSINESS_EXAMPLES.md` §5.1 scope boundary.
- **Alternatives considered**: Optional custom fields. Rejected because they would let clinical data in without a privacy review (P12 prerequisite).

## R17. Naming of states and events

- **Decision**: States are lowercase `snake_case`. Event types are `<resource>.<past_tense_verb>`, where the resource is the singular API resource name. Appointment events use `appointment.*`, capacity reservations use `capacity_booking.*`, and customer events use `customer.*`. The roadmap's contract coverage table (`booking.*`, `contact.*`) is updated during implementation.
- **Rationale**: The roadmap marks those families as proposed. FR-002 requires appointment and capacity booking to stay distinct, and the glossary uses Customer, not Contact.
- **Alternatives considered**: Keep `booking.*` as an umbrella. Rejected because it collapses two lifecycles that the spec requires to be distinguished.

## R18. Cross-entity tenant consistency

- **Decision**: Every tenant-owned row carries a non-null `workspace` reference. When a service links two tenant-owned rows, it loads both through workspace-scoped selectors. Each feature adds a cross-workspace reference test. Composite foreign keys are optional and used only where an invariant needs them.
- **Rationale**: The ORM handles single-column foreign keys directly. The scoped-selector rule is already mandatory (restrictions §2, §10).
- **Alternatives considered**: Composite (`workspace_id`, `id`) foreign keys everywhere. Rejected as heavy ORM work without proven need.

## R19. Frontend location and relationship to the contracts

- **Decision**: The dashboard and public web UI is a React (TypeScript, Vite, React Query) application in a separate root folder, `frontend/`, next to the Django `apps/`. It is a client of the same `/v1` API as external clients and uses the conventions in [contracts/](./contracts/). It gets no private backend endpoints and holds no business rules. P0.03 scaffolds it. This feature creates no frontend code.
- **Rationale**: Confirmed by the product owner (2026-12-21). It matches `AGENTS.md` §1 and `docs/architecture.md`. One shared API means every UI action is also available to integrations, as the roadmap requires.
- **Alternatives considered**: Django templates. Rejected because the stack specifies React and the UI must be bilingual with RTL/LTR layout. A separate frontend-only API (BFF). Rejected because it duplicates contracts and breaks the rule that every channel uses the same services.

## Open decisions for later features

| Decision | Owner feature | Notes |
| --- | --- | --- |
| Whether `requested` appointments consume availability | P4.03 / P4.08 | Affects conflict checks and public booking UX |
| Appointment holds before payment | P4.07 / P10.01 | Only if paid booking is in scope |
| Guest (no customer record) bookings and identity policy defaults | P3.05 / P4.07 | Choose among `REUSE_EXISTING` / `ALLOW_DISTINCT` / guest |
| Customer matching identifiers and phone/email normalization | P3.05 | Normalize carefully; never merge on weak identifiers |
| Appointment beneficiary distinct from booker | P4.06 | Not needed for the solo pilot unless validated |
| Cancellation, approval and reschedule windows | P4.03 / P4.08 / P4.10 | Workspace-configurable policies |
| Role preset permission matrix | P1.06 | Owner / Provider / Receptionist presets |
| Plan catalog, entitlements and limits | P1.07 / P5.02 | Requires a commercial decision |
| Audit history owner module and retention | P1.08 | `workspaces` vs dedicated module |
| Idempotency key retention, rate limit values | P2.03 | Measured, not invented |
| Webhook retry schedule, timeouts, signature details, endpoint disablement | P2.04 / P2.05 | Conventions fix semantics only |
| API credential restriction to branch scope | P2.01 / P6.02 | Workspace-wide in v1 |
| Professional profile vs business profile split | P3.01 / P3.07 | One profile entity initially |
| Internal primary key type and money storage precision | P0.02 / P3.03 | Contract stays opaque/decimal |
| Cross-workspace free/busy sharing | P13.02 | Requires explicit authorization and privacy review |
| Frontend conventions: RTL/LTR layout, translation keys, locale date/number/money formatting, mapping error codes to messages | P0.03 | Builds on the contract formats defined here |
| End-customer account history across workspaces | Post-P5 | Must not merge workspace customer records |
