# Phase 1 Data Model: Domain Vocabulary, Ownership and Initial ERD (P0.01)

> Superseded by [published documentation](../../docs/domain-model.md) — edit the published docs, not this draft.

**Feature**: `001-domain-foundation` | **Date**: 2026-12-21 | **Research**: [research.md](./research.md)

> [!NOTE]
> This is a **conceptual** model. Attributes are indicative and are not final columns. Exact fields, constraints and migrations are decided in the feature that first implements each entity (FR-012). Lifecycles marked *proposed* are finalized in the named roadmap feature.

## 1. Glossary

| Term | Definition | Not to be confused with | Module |
| --- | --- | --- | --- |
| **User** | A person's platform account and credentials. A user can be an owner, a member and an end customer at once. | Customer (a workspace record), Membership | `identity` |
| **Workspace** | The tenant and the primary ownership boundary for one business or professional activity. | Branch (a subdivision, not a tenant) | `workspaces` |
| **Owner** | The single User who owns a workspace. A user owns at most one workspace. | Owner role membership (the permission record the owner also holds) | `workspaces` |
| **Membership** | A User's relationship to a workspace, with a role and optional branch/department scope. | Ownership; Provider | `workspaces` |
| **Branch** | Optional organizational subdivision used to scope people, operations and records. | Location (a place of delivery) | `workspaces` |
| **Department** | Optional subdivision inside a branch, such as cardiology or front desk. | Role | `workspaces` |
| **Role** | A named set of permissions defined per workspace and assigned through memberships. | Entitlement | `workspaces` |
| **Entitlement** | A capability or usage limit the workspace's plan enables, such as `appointment_booking` or a provider limit. | Role (who may act versus what the workspace may use) | `workspaces` |
| **Professional Profile** | The approved public identity of a workspace: name, bio, published locations and services, booking link. Draft until published. | Workspace settings (private) | `catalog` |
| **Location** | A physical or virtual place where services are delivered, with its own IANA time zone. | Branch | `catalog` |
| **Service** | An offering with business-defined details: name, booking model (appointment or capacity), duration, price. | Occurrence (a scheduled instance) | `catalog` |
| **Provider** | A workspace-scoped person eligible to deliver services. May link to a Membership. | Membership; User | `catalog` |
| **Provider Assignment** | Eligibility of a Provider to deliver a Service at a Location. | Schedule | `catalog` |
| **Schedule** | Weekly working hours of a Provider at a Location, plus breaks, holidays and exceptions. | Availability (computed, advisory) | `catalog` |
| **Availability** | Computed, advisory free time derived from schedules, policies and existing reservations. Never stored as truth. | Appointment | `booking` (query) |
| **Resource** | An exclusive bookable asset (room, chair, pitch, equipment) that can constrain a reservation. | Provider | `catalog` |
| **Customer** | A workspace-scoped contact who books or buys. Matching and repeat policies are workspace-configurable. | User; Participant; Lead | `customers` |
| **Appointment** | An exclusive time-interval reservation `[start, end)` of a Provider (and optional Resources) at a Location for a Service. | Capacity Booking; Payment | `booking` |
| **Occurrence** | A scheduled instance of a capacity Service (departure, class, event session) with finite total capacity. | Service | `booking` |
| **Capacity Booking** | A reservation of a quantity from one Occurrence. While in the `held` state it consumes capacity until it expires. | Appointment | `booking` |
| **Hold** | The `held` state of a Capacity Booking (and of an Appointment if P4 adopts holds). It consumes availability until confirmed, released or expired. | Pending payment | `booking` |
| **Participant** | A person included in a Capacity Booking, such as a passenger or attendee, distinct from the booking Customer. | Customer | `booking` |
| **Billing Record** | A statement of an amount due or issued (invoice, receipt, due) in a fixed currency. | Payment Attempt | `billing` |
| **Payment Attempt** | One interaction with a payment gateway to settle a Billing Record, bound to its original gateway and merchant. | Billing Record; booking state | `payments` |
| **API Credential** | A revocable external-client identity bound to one workspace, with declared permission scopes. The secret is shown once. | Session; Membership | `integrations` |
| **Webhook Endpoint** | A workspace-registered HTTPS destination with subscribed event types and a signing secret. | API Credential | `integrations` |
| **Event** | An immutable record of one committed domain change, recorded in the same transaction as the change. | Webhook Delivery | `integrations` |
| **Webhook Delivery** | One attempt to deliver an Event to one Webhook Endpoint, with its outcome. | Event | `integrations` |
| **Idempotency Key** | A caller-supplied key that makes a retried critical request return the original result instead of repeating it. | Duplicate customer detection | shared convention, stored by the owning service |

### Lifecycle pairs (FR-002 / SC-002)

| Pair | Distinction |
| --- | --- |
| Workspace ownership vs membership | Ownership is a unique User→Workspace fact, at most one per user, changed only by explicit transfer. Membership grants scoped permissions, can exist in many workspaces, and can be revoked without affecting ownership. |
| Role vs entitlement | A role decides *who* may perform an action. An entitlement decides *whether the workspace may use* the capability at all. Both must allow an action. |
| Customer vs booking participant | A Customer is the workspace's persistent contact and booker. A Participant is a person included in a specific reservation, who may not be a Customer. |
| Appointment vs capacity booking | An appointment consumes an exclusive interval (no overlap per provider or resource). A capacity booking consumes a quantity (sum of active quantities ≤ capacity). |
| Booking vs payment | Booking state describes the reservation. Payment state describes settlement with a gateway. A pending checkout or redirect never changes booking state. Late payments are reconciled explicitly. |
| Event vs delivery attempt | An event is recorded once per committed change and keeps one stable ID. Deliveries are many attempts per endpoint, each with its own outcome, and they never create new events. |

## 2. Module ownership

| Module | Owns (conceptual entities) | Depends on (reads through public services or selectors) |
| --- | --- | --- |
| `identity` | User, Session | — |
| `workspaces` | Workspace, Membership, Branch, Department, Role, Entitlement | `identity` |
| `catalog` | Professional Profile, Location, Service, Provider, Provider Assignment, Schedule, Resource | `workspaces` |
| `customers` | Customer | `workspaces` |
| `booking` | Appointment, Occurrence, Capacity Booking, Participant | `catalog`, `customers`, `workspaces` |
| `billing` | Billing Record | `workspaces`, `customers` |
| `payments` | Payment Attempt (and later refunds and gateway adapters) | `billing`, `workspaces` |
| `integrations` *(new, ADR-0002)* | API Credential, Webhook Endpoint, Event, Webhook Delivery | `workspaces`. Domain modules call its `record_event` service inside their transaction. |
| `crm`, `orders`, `legal` | Out of scope for P0.01. Each defines its entities in P9, P11 and P12. | — |

Platform-level (not tenant-owned): User, Session, plan catalog, business template catalog.

## 3. Initial entity relationship map

Every entity except User and Session carries a non-null `workspace` reference. These links are left out of the diagrams for readability, except where the workspace is the direct parent.

### 3a. Identity, tenancy and integrations

```mermaid
erDiagram
    USER ||--o| WORKSPACE : "owns (max 1)"
    USER ||--o{ MEMBERSHIP : holds
    WORKSPACE ||--o{ MEMBERSHIP : grants
    WORKSPACE ||--o{ ROLE : defines
    ROLE ||--o{ MEMBERSHIP : "assigned via"
    WORKSPACE ||--o{ BRANCH : "optionally has"
    BRANCH ||--o{ DEPARTMENT : "optionally has"
    BRANCH |o--o{ MEMBERSHIP : "optionally scopes"
    DEPARTMENT |o--o{ MEMBERSHIP : "optionally scopes"
    WORKSPACE ||--o{ ENTITLEMENT : "is granted"
    WORKSPACE ||--o{ API_CREDENTIAL : issues
    WORKSPACE ||--o{ WEBHOOK_ENDPOINT : registers
    WORKSPACE ||--o{ EVENT : records
    EVENT ||--o{ WEBHOOK_DELIVERY : "attempted as"
    WEBHOOK_ENDPOINT ||--o{ WEBHOOK_DELIVERY : receives

    WORKSPACE {
        uuid id
        uuid owner_user_id "unique"
        string default_locale
        string time_zone
        string currency
    }
    MEMBERSHIP {
        uuid id
        uuid user_id
        uuid role_id
        uuid branch_id "nullable"
        uuid department_id "nullable"
        string status
    }
    EVENT {
        uuid id "stable across retries"
        string type
        int version
        datetime occurred_at
    }
```

### 3b. Catalog, customers, booking and money

```mermaid
erDiagram
    WORKSPACE ||--o| PROFESSIONAL_PROFILE : publishes
    WORKSPACE ||--o{ LOCATION : operates
    BRANCH |o--o{ LOCATION : "optionally scopes"
    WORKSPACE ||--o{ SERVICE : offers
    WORKSPACE ||--o{ PROVIDER : "lists"
    MEMBERSHIP |o--o| PROVIDER : "may act as"
    PROVIDER ||--o{ PROVIDER_ASSIGNMENT : has
    SERVICE ||--o{ PROVIDER_ASSIGNMENT : "delivered via"
    LOCATION ||--o{ PROVIDER_ASSIGNMENT : at
    PROVIDER ||--o{ SCHEDULE : "works by"
    LOCATION ||--o{ SCHEDULE : "applies at"
    WORKSPACE ||--o{ RESOURCE : owns
    WORKSPACE ||--o{ CUSTOMER : keeps
    CUSTOMER ||--o{ APPOINTMENT : books
    SERVICE ||--o{ APPOINTMENT : "reserved for"
    PROVIDER ||--o{ APPOINTMENT : delivers
    LOCATION ||--o{ APPOINTMENT : "takes place at"
    RESOURCE }o--o{ APPOINTMENT : "optionally constrains"
    SERVICE ||--o{ OCCURRENCE : "scheduled as"
    OCCURRENCE ||--o{ CAPACITY_BOOKING : "reserves quantity of"
    CUSTOMER ||--o{ CAPACITY_BOOKING : books
    CAPACITY_BOOKING ||--o{ PARTICIPANT : includes
    CUSTOMER ||--o{ BILLING_RECORD : "is billed by"
    BILLING_RECORD ||--o{ PAYMENT_ATTEMPT : "settled by"

    LOCATION {
        uuid id
        uuid branch_id "nullable"
        string kind "physical or virtual"
        string time_zone "IANA"
    }
    SERVICE {
        uuid id
        string booking_model "appointment or capacity"
        int duration_minutes
        decimal price_amount "nullable"
        string currency
    }
    APPOINTMENT {
        uuid id
        datetime start_at
        datetime end_at "half-open [start, end)"
        string status
    }
    OCCURRENCE {
        uuid id
        datetime start_at
        int total_capacity
        int reserved_quantity
    }
    CAPACITY_BOOKING {
        uuid id
        int quantity
        string status
        datetime hold_expires_at "nullable"
    }
    PAYMENT_ATTEMPT {
        uuid id
        string gateway "fixed per attempt"
        decimal amount "immutable"
        string currency "immutable"
        string status
    }
```

## 4. Ownership and access scope (FR-004, FR-005, FR-007 / SC-001)

Actor columns describe the **maximum** reach of each actor class. Members and external clients are further limited by role permissions or credential scopes, entitlements, and branch/department scope. "—" means no access.

| Entity | Tenant owner | Narrower scope | Owner | Member | Public visitor | External client |
| --- | --- | --- | --- | --- | --- | --- |
| User | None (platform account) | — | Self only | Self only. Workspaces see member display fields. | — | — |
| Workspace | Is the tenant | — | Manage | Read basic settings | Via published profile only | Read/update allowed fields of `current` |
| Membership | Workspace | Branch, department | Manage | Read own; manage if permitted | — | Read/manage if scoped (P6) |
| Branch / Department | Workspace | Department within branch | Manage | Read within scope | — | Read if scoped |
| Role | Workspace | — | Manage (presets copied per workspace) | Read own | — | — |
| Entitlement | Workspace (granted by plan) | — | Read; change via plan | Read effective | — | Read effective |
| Professional Profile | Workspace | — | Manage, publish | Per role | Published fields only | Read published |
| Location | Workspace | Optional branch | Manage | Within branch scope | Published public fields | Per scope |
| Service | Workspace | Optional branch via locations | Manage | Within scope | Published services | Per scope |
| Provider / Assignment | Workspace | Branch, department | Manage | Within scope | Published display name | Per scope |
| Schedule | Workspace | Location's branch | Manage | Within scope | Derived availability only | Per scope |
| Resource | Workspace | Branch | Manage | Within scope | Derived availability only | Per scope |
| Customer | Workspace | Optional branch restriction (P6.02) | Manage | Within scope | — (the requester sees only their own confirmation) | Per scope |
| Appointment | Workspace | Location's branch; provider's department | Manage | Within scope | Create via public booking; see own confirmation | Per scope |
| Occurrence | Workspace | Branch | Manage | Within scope | Published remaining capacity | Per scope |
| Capacity Booking / Participant | Workspace | Occurrence's branch | Manage | Within scope | Create via public booking; see own | Per scope |
| Billing Record | Workspace | Branch where applicable | Manage | Per role | Own record via secure link (later) | Per scope |
| Payment Attempt | Workspace | Inherits billing record | Read | Per role | Gateway-hosted checkout only | Read state per scope |
| API Credential | Workspace | Workspace-wide in v1 | Manage; secret shown once | Per role | — | Introspect self only |
| Webhook Endpoint | Workspace | — | Manage | Per role | — | Manage if scoped |
| Event / Webhook Delivery | Workspace | Events tagged with their resource's scope | Read history, replay | Per role | — | Receive subscribed and authorized events; read history if scoped |

**Rule:** Every row above except User is resolved only inside the authorized workspace. A record outside the actor's workspace or readable scope is reported as not found. Caches, background tasks, media and credentials carry the workspace ID and recheck scope on use.

## 5. Key invariants (indicative enforcement)

| ID | Invariant | Indicative enforcement | Verified in |
| --- | --- | --- | --- |
| I1 | A user owns at most one workspace | Unique `workspace.owner_user_id`; idempotent provisioning | P1.04 |
| I2 | One membership per (workspace, user). The owner membership cannot be revoked without a transfer. | Unique constraint plus guarded service | P1.06 |
| I3 | Linked tenant rows share one workspace | Scoped selectors in services; cross-workspace reference tests | Every feature (R18) |
| I4 | A department belongs to a branch of the same workspace | FK plus service validation | P6.02 |
| I5 | No overlapping availability-consuming appointments per provider or per resource, `[start, end)` plus buffers | PostgreSQL exclusion constraint or lock on provider row and recheck | P4.05, P7.02 |
| I6 | Active reserved quantity ≤ total capacity, never below zero | Lock occurrence row or conditional atomic update | P8.02, P8.03 |
| I7 | Customer uniqueness only within a workspace and only under a strict policy | Partial unique on normalized identifier per policy | P3.05 |
| I8 | Payment amount, currency and gateway are immutable per attempt. Provider transaction reference is unique per (gateway, merchant). | Constraints; no update path | P10.01, P10.02 |
| I9 | Events are immutable and recorded atomically with the change | Insert in the same transaction; no update path | P2.05 |
| I10 | Credential and signing secrets are never stored or logged in plaintext | Hashed credential secret; encrypted signing secret | P2.01, P2.04 |
| I11 | Idempotency key unique per (workspace, caller, operation, key) | Durable unique constraint plus fingerprint | P2.03 |
| I12 | No clinical data fields exist | Model review; template setting `collect_clinical_information: false` | P3, P4 reviews |

## 6. Lifecycles (proposed)

### Appointment (finalized in P4)

```mermaid
stateDiagram-v2
    [*] --> requested : created, approval required
    [*] --> confirmed : created, auto-confirm
    requested --> confirmed : confirm
    requested --> declined : decline
    requested --> cancelled : cancel
    confirmed --> checked_in : check in
    confirmed --> cancelled : cancel
    confirmed --> no_show : mark no-show
    checked_in --> completed : complete
    declined --> [*]
    cancelled --> [*]
    no_show --> [*]
    completed --> [*]
```

`confirmed` and `checked_in` consume availability. Whether `requested` does is an open decision for P4. Rescheduling changes the interval of a `requested` or `confirmed` appointment in place. It is a guarded operation, not a state, and it keeps the original interval if it fails.

### Capacity Booking (finalized in P8)

```mermaid
stateDiagram-v2
    [*] --> held : reserve quantity
    held --> confirmed : confirm before expiry
    held --> expired : hold expires
    held --> cancelled : release
    confirmed --> cancelled : cancel
    expired --> [*]
    cancelled --> [*]
```

`held` and `confirmed` consume capacity. Capacity is released exactly once when the booking leaves those states.

### Payment Attempt (finalized in P10)

```mermaid
stateDiagram-v2
    [*] --> pending : initiate with gateway
    pending --> succeeded : verified callback or lookup
    pending --> failed : verified failure
    pending --> unknown : timeout or missing callback
    unknown --> succeeded : reconcile
    unknown --> failed : reconcile
    succeeded --> [*]
    failed --> [*]
```

Refunds are separate records (P10.03). A payment that succeeds after its booking expired or was cancelled is reconciled explicitly and never confirms the booking automatically.

### Membership, API credential and webhook delivery

```mermaid
stateDiagram-v2
    state Membership {
        [*] --> invited
        invited --> active : accept
        invited --> revoked : withdraw or expire
        active --> revoked : revoke
    }
    state ApiCredential {
        [*] --> cred_active
        cred_active --> cred_revoked : revoke or rotate
    }
    state WebhookDelivery {
        [*] --> pending
        pending --> succeeded : 2xx
        pending --> retry_scheduled : non-2xx or timeout
        retry_scheduled --> succeeded : 2xx
        retry_scheduled --> exhausted : attempts used up
    }
```

Rotating a credential issues a new credential and revokes the old one, optionally after a bounded grace period (P2.01). A solo owner's membership starts `active` at provisioning.

## 7. Solo clinic trace (SC-003)

Dr. Ahmed runs two clinics alone. No branches, departments, staff or clinical data are needed.

| # | Actor | Operation | Entities touched (module) | Scope check | Event recorded |
| --- | --- | --- | --- | --- | --- |
| 1 | Visitor | Register and verify an account | User (`identity`) | — | — (platform, not workspace) |
| 2 | User | Create owned workspace, idempotent | Workspace, owner Membership, role presets, Entitlements (`workspaces`) | Unique owner (I1) | `workspace.created` |
| 3 | Owner | Add "Cairo clinic" and "Shebin clinic" | 2 × Location, no branch (`catalog`) | Workspace | `location.created` ×2 |
| 4 | Owner | Define "Consultation", 20 min, 300.00 EGP | Service, `booking_model = appointment` (`catalog`) | Workspace | `service.created` |
| 5 | Owner | Register self as provider and assign to both locations | Provider linked to owner Membership; 2 × Provider Assignment (`catalog`) | Same-workspace links (I3) | `provider.assigned` ×2 |
| 6 | Owner | Set weekly hours per location | Schedule ×2 (`catalog`) | Workspace | `schedule.updated` ×2 |
| 7 | Owner | Publish profile and booking link | Professional Profile (`catalog`) | Entitlement `professional_profile` | `profile.published` |
| 8 | Public visitor | Book a consultation at the Cairo clinic | Customer per identity policy (`customers`); Appointment `requested` (`booking`) | Published offering; atomic slot check (I5); idempotency key | `customer.created`, `appointment.created` |
| 9 | Owner | Confirm request | Appointment → `confirmed` | Permission `appointments:confirm`; guarded transition | `appointment.confirmed` |
| 10 | Owner | Check in and complete | Appointment → `checked_in` → `completed` | Guarded transitions | `appointment.checked_in`, `appointment.completed` |

All steps can be done through the dashboard or an external client using the same services, as the roadmap requires. Payment is optional and is not needed for this trace.
