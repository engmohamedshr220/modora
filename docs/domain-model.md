# Modora Domain Model

**Status:** Accepted baseline for P1+ features; source spec `specs/001-domain-foundation/`

This is the published domain model. The [Spec Kit model draft](../specs/001-domain-foundation/data-model.md) records the original design.

- [Architecture overview](architecture.md)
- [Contract conventions](contract-conventions.md)

Local project references (kept outside Git): `BUSINESS_EXAMPLES.md` and `MODORA_CODING_RESTRICTIONS.md`.

## Glossary

| Term | Definition | Not to be confused with | Module | Arabic term |
| --- | --- | --- | --- | --- |
| **User** | A person's platform account and credentials. A user can be an owner, a member and an end customer at once. | Customer (a workspace record), Membership | `identity` | مستخدم (proposed — owner review) |
| **Workspace** | The tenant and the primary ownership boundary for one business or professional activity. | Branch (a subdivision, not a tenant) | `workspaces` | مساحة العمل (proposed — owner review) |
| **Owner** | The single User who owns a workspace. A user owns at most one workspace. | Owner role membership (the permission record the owner also holds) | `workspaces` | المالك (proposed — owner review) |
| **Membership** | A User's relationship to a workspace, with a role and optional branch/department scope. | Ownership; Provider | `workspaces` | العضوية (proposed — owner review) |
| **Branch** | Optional organizational subdivision used to scope people, operations and records. | Location (a place of delivery) | `workspaces` | الفرع (proposed — owner review) |
| **Department** | Optional subdivision inside a branch, such as cardiology or front desk. | Role | `workspaces` | القسم (proposed — owner review) |
| **Role** | A named set of permissions defined per workspace and assigned through memberships. | Entitlement | `workspaces` | الدور (proposed — owner review) |
| **Entitlement** | A capability or usage limit the workspace's plan enables, such as `appointment_booking` or a provider limit. | Role (who may act versus what the workspace may use) | `workspaces` | الصلاحية (proposed — owner review) |
| **Professional Profile** | The approved public identity of a workspace: name, bio, published locations and services, booking link. Draft until published. | Workspace settings (private) | `catalog` | الملف المهني (proposed — owner review) |
| **Location** | A physical or virtual place where services are delivered, with its own IANA time zone. | Branch | `catalog` | الموقع (proposed — owner review) |
| **Service** | An offering with business-defined details: name, booking model (appointment or capacity), duration, price. | Occurrence (a scheduled instance) | `catalog` | الخدمة (proposed — owner review) |
| **Provider** | A workspace-scoped person eligible to deliver services. May link to a Membership. | Membership; User | `catalog` | مقدم الخدمة (proposed — owner review) |
| **Provider Assignment** | Eligibility of a Provider to deliver a Service at a Location. | Schedule | `catalog` | تعيين مقدم الخدمة (proposed — owner review) |
| **Schedule** | Weekly working hours of a Provider at a Location, plus breaks, holidays and exceptions. | Availability (computed, advisory) | `catalog` | الجدول الزمني (proposed — owner review) |
| **Availability** | Computed, advisory free time derived from schedules, policies and existing reservations. Never stored as truth. | Appointment | `booking` (query) | التوافر (proposed — owner review) |
| **Resource** | An exclusive bookable asset (room, chair, pitch, equipment) that can constrain a reservation. | Provider | `catalog` | المورد (proposed — owner review) |
| **Customer** | A workspace-scoped contact who books or buys. Matching and repeat policies are workspace-configurable. | User; Participant; Lead | `customers` | العميل (proposed — owner review) |
| **Lead** | A workspace-scoped sales inquiry with contact details, source, organizational scope and optional staff assignment. Lead capture does not create or modify a Customer. | Customer; Deal | `crm` | عميل محتمل (proposed — owner review) |
| **Appointment** | An exclusive time-interval reservation `[start, end)` of a Provider (and optional Resources) at a Location for a Service. | Capacity Booking; Payment | `booking` | الموعد (proposed — owner review) |
| **Occurrence** | A scheduled instance of a capacity Service (departure, class, event session) with finite total capacity. | Service | `booking` | الجلسة المجدولة (proposed — owner review) |
| **Capacity Booking** | A reservation of a quantity from one Occurrence. While in the `held` state it consumes capacity until it expires. | Appointment | `booking` | حجز سعة (proposed — owner review) |
| **Hold** | The `held` state of a Capacity Booking (and of an Appointment if P4 adopts holds). It consumes availability until confirmed, released or expired. | Pending payment | `booking` | الحجز المؤقت (proposed — owner review) |
| **Participant** | A person included in a Capacity Booking, such as a passenger or attendee, distinct from the booking Customer. | Customer | `booking` | المشارك (proposed — owner review) |
| **Billing Record** | A statement of an amount due or issued (invoice, receipt, due) in a fixed currency. | Payment Attempt | `billing` | السجل المالي (proposed — owner review) |
| **Payment Attempt** | One interaction with a payment gateway to settle a Billing Record, bound to its original gateway and merchant. | Billing Record; booking state | `payments` | محاولة الدفع (proposed — owner review) |
| **API Credential** | A revocable external-client identity bound to one workspace, with declared permission scopes. The secret is shown once. | Session; Membership | `integrations` | بيانات اعتماد واجهة برمجة التطبيقات (proposed — owner review) |
| **Webhook Endpoint** | A workspace-registered HTTPS destination with subscribed event types and a signing secret. | API Credential | `integrations` | نقطة نهاية ويب هوك (proposed — owner review) |
| **Event** | An immutable record of one committed domain change, recorded in the same transaction as the change. | Webhook Delivery | `integrations` | الحدث (proposed — owner review) |
| **Webhook Delivery** | Delivery of one Event to one Webhook Endpoint. Each send is an attempt with its own outcome. | Event; individual delivery attempt | `integrations` | تسليم ويب هوك (proposed — owner review) |
| **Idempotency Key** | A caller-supplied key that makes a retried critical request return the original result instead of repeating it. | Duplicate customer detection | shared convention, stored by the owning service | مفتاح إكرارية (proposed — owner review) |

### Lifecycle pairs (FR-002 / SC-002)

| Pair | Distinction |
| --- | --- |
| Workspace ownership vs membership | Ownership is a unique User→Workspace fact, at most one per user, changed only by explicit transfer. Membership grants scoped permissions, can exist in many workspaces, and can be revoked without affecting ownership. |
| Role vs entitlement | A role decides *who* may perform an action. An entitlement decides *whether the workspace may use* the capability at all. Both must allow an action. |
| Customer vs booking participant | A Customer is the workspace's persistent contact and booker. A Participant is a person included in a specific reservation, who may not be a Customer. |
| Appointment vs capacity booking | An appointment consumes an exclusive interval (no overlap per provider or resource). A capacity booking consumes a quantity (sum of active quantities ≤ capacity). |
| Lead vs Customer | A Lead records sales interest and remains independent of the Customer booking record. Matching contact information does not merge either record. |
| Booking vs payment | Booking state describes the reservation. Payment state describes settlement with a gateway. A pending checkout or redirect never changes booking state. Late payments are reconciled explicitly. |
| Event vs delivery attempt | An event is recorded once per committed transition and keeps one stable ID. A delivery tracks that event for one endpoint. Each attempt has its own outcome and uses the same event ID. |

## Module ownership

| Module | Owns (conceptual entities) | Depends on (reads through public services or selectors) |
| --- | --- | --- |
| `identity` | User, Session | — |
| `workspaces` | Workspace, Membership, Branch, Department, Role, Entitlement | `identity` |
| `catalog` | Professional Profile, Location, Service, Provider, Provider Assignment, Schedule, Resource | `workspaces` |
| `customers` | Customer | `workspaces` |
| `booking` | Appointment, Occurrence, Capacity Booking, Participant | `catalog`, `customers`, `workspaces` |
| `billing` | Billing Record | `workspaces`, `customers` |
| `payments` | Payment Attempt (and later refunds and gateway adapters) | `billing`, `workspaces` |
| `integrations` *(new, ADR-0002)* | API Credential, Webhook Endpoint, Event, Webhook Delivery and its attempts | `workspaces`. Domain modules call its `record_event` service inside their transaction. |
| `crm` | Lead (P9.01), Deal, Pipeline, and Deal-linked Follow-up (P9.02–P9.03). Follow-ups own due time, assignee, lifecycle, and private activity history. | `workspaces`, `integrations`, `identity` |
| `orders`, `legal` | Out of scope for P0.01. Each defines its entities in P11 and P12. | — |

Platform-level (not tenant-owned): User, Session, plan catalog, business template catalog.

## Entity relationship map

Every tenant-owned entity carries a non-null `workspace` reference. These links are left out of the diagrams for readability, except where the workspace is the direct parent.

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
    EVENT ||--o{ WEBHOOK_DELIVERY : "delivered via"
    WEBHOOK_ENDPOINT ||--o{ WEBHOOK_DELIVERY : receives
    WEBHOOK_DELIVERY ||--o{ DELIVERY_ATTEMPT : tracks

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
    CAPACITY_BOOKING ||--|{ PARTICIPANT : includes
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

### 3c. CRM sales workflow

```mermaid
erDiagram
    WORKSPACE ||--o{ LEAD : captures
    LEAD ||--o| DEAL : converts_to
    WORKSPACE ||--o| PIPELINE : configures
    PIPELINE ||--|{ PIPELINE_STAGE : defines
    DEAL }o--|| PIPELINE_STAGE : occupies
    DEAL ||--o{ FOLLOW_UP : schedules
    MEMBERSHIP ||--o{ FOLLOW_UP : assigned_to
    DEAL ||--o{ DEAL_ACTIVITY : records
    FOLLOW_UP |o--o{ DEAL_ACTIVITY : annotates

    FOLLOW_UP {
        uuid id
        uuid workspace_id
        uuid deal_id
        uuid assignee_membership_id
        datetime due_at "UTC instant"
        string status
        int version
        datetime resolved_at "nullable"
    }
```

CRM owns all three workflow aggregates. Follow-up assignment, due-time conversion, state transitions, and event/audit recording run through CRM application use cases; cross-module permission, timezone, assignee, audit, and event capabilities use their public Workspaces and Integrations interfaces. Provider completion requires the provider's own in-scope assignment. The stored due instant remains UTC when the workspace display zone changes.

## Ownership and access scope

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
| Event / Webhook Delivery / Delivery Attempt | Workspace | Delivery and attempts inherit the event's resource scope | Read history, replay | Per role | — | Receive subscribed and authorized events; read history if scoped |

**Rule:** Every row above except User is resolved only inside the authorized workspace. A record outside the actor's workspace or readable scope is reported as not found. Caches, background tasks, media and credentials carry the workspace ID and recheck scope on use.

## Invariants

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
| I11 | Workspace operations scope idempotency keys by workspace, caller and operation. Workspace provisioning scopes them by authenticated user and operation, including retries. | Durable unique constraint plus fingerprint | P1.04, P2.03 |
| I12 | No clinical data fields exist | Model review; template setting `collect_clinical_information: false` | P3, P4 reviews |

## Lifecycles

### Appointment (proposed, finalized in P4)

```mermaid
stateDiagram-v2
    [*] --> requested : created, approval required
    [*] --> confirmed : created, auto-confirm
    requested --> confirmed : confirm
    requested --> declined : decline
    requested --> cancelled : cancel
    requested --> expired : approval deadline passes
    confirmed --> checked_in : check in
    confirmed --> cancelled : cancel
    confirmed --> no_show : mark no-show
    checked_in --> completed : complete
    declined --> [*]
    expired --> [*]
    cancelled --> [*]
    no_show --> [*]
    completed --> [*]
```

`confirmed` and `checked_in` consume availability. A `requested` appointment consumes availability before its approval deadline. Rescheduling changes the interval of a `requested` or `confirmed` appointment in place and keeps the original interval if the guarded operation fails.

### Capacity Booking (proposed, finalized in P8)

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

### Payment Attempt (proposed, finalized in P10)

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
        pending --> retry_scheduled : failed, attempts remain
        retry_scheduled --> pending : retry due
        pending --> exhausted : final attempt failed
        exhausted --> pending : authorized replay
        succeeded --> pending : authorized replay
    }
```

Rotating a credential issues a new credential and revokes the old one, optionally after a bounded grace period (P2.01). A solo owner's membership starts `active` at provisioning.

The delivery state tracks progress for the event and endpoint. Each send records a separate attempt outcome. Replay keeps the same event ID and prior attempt history.

## Solo clinic trace

Dr. Ahmed runs two clinics alone. No branches, departments, staff or clinical data are needed.

| # | Actor | Operation | Entities touched (module) | Scope check | Event recorded |
| --- | --- | --- | --- | --- | --- |
| 1 | Visitor | Register and verify an account | User (`identity`) | — | — (platform, not workspace) |
| 2 | Authenticated user | Create owned workspace, idempotent | Workspace, owner Membership, role presets, Entitlements (`workspaces`) | Platform eligibility, unique owner (I1), user-scoped idempotency (I11) | `workspace.created` |
| 3 | Owner | Add "Cairo clinic" and "Shebin clinic" | 2 × Location, no branch (`catalog`) | Workspace | `location.created` ×2 |
| 4 | Owner | Define "Consultation", 20 min, 300.00 EGP | Service, `booking_model = appointment` (`catalog`) | Workspace | `service.created` |
| 5 | Owner | Register self as provider and assign to both locations | Provider linked to owner Membership; 2 × Provider Assignment (`catalog`) | Same-workspace links (I3) | `provider.assigned` ×2 |
| 6 | Owner | Set weekly hours per location | Schedule ×2 (`catalog`) | Workspace | `schedule.updated` ×2 |
| 7 | Owner | Publish profile and booking link | Professional Profile (`catalog`) | Entitlement `professional_profile` | `profile.published` |
| 8 | Public visitor | Book a consultation at the Cairo clinic as a new customer | New Customer per identity policy (`customers`); Appointment `requested` (`booking`) | Published offering; atomic slot check (I5); idempotency key | `customer.created` and `appointment.created` in the same transaction |
| 9 | Owner | Confirm request | Appointment → `confirmed` | Permission `appointments:confirm`; guarded transition | `appointment.confirmed` |
| 10 | Owner | Check in and complete | Appointment → `checked_in` → `completed` | Guarded transitions | `appointment.checked_in`, `appointment.completed` |

Steps 1–2 use the platform account and provisioning flows. Once the workspace exists, the dashboard and appropriately scoped external clients use the same services for workspace operations. In step 8, the public booking link resolves the workspace from the published profile and calls the shared booking service. Payment is optional.

## Open decisions

| Decision | Owner feature | Notes |
| --- | --- | --- |
| Appointment holds before payment | P4.07 / P10.01 | Only if paid booking is in scope |
| Guest (no customer record) bookings and identity policy defaults | P3.05 / P4.07 | Choose among `REUSE_EXISTING` / `ALLOW_DISTINCT` / guest |
| Customer matching identifiers and phone/email normalization | P3.05 | Normalize carefully; never merge on weak identifiers |
| Appointment beneficiary distinct from booker | P4.06 | Not needed for the solo pilot unless validated |
| Role preset permission matrix | P1.06 | Owner / Provider / Receptionist presets |
| Plan catalog, entitlements and limits | P1.07 / P5.02 | Requires a commercial decision |
| Audit history retention | P1.08 and production policy | P1.08 plans Workspaces-owned capture without automatic expiry. Production retention duration and controlled purge remain open. [Design decisions](../specs/012-scoped-audit-history/research.md#retention-and-write-access). |
| Idempotency key retention, rate limit values | P2.03 | Measured, not invented |
| Webhook retry schedule, timeouts, signature details, endpoint disablement | P2.04 / P2.05 | Conventions fix semantics only |
| API credential restriction to branch scope | P2.01 / P6.02 | Workspace-wide in v1 |
| Professional profile vs business profile split | P3.01 / P3.07 | One profile entity initially |
| Money storage precision | P3.03 | Contract stays decimal. [P0.02](../specs/002-local-runtime/spec.md) sets Django’s internal default to `BigAutoField`; public identifiers remain opaque UUIDs. |
| Cross-workspace free/busy sharing | P13.02 | Requires explicit authorization and privacy review |
| Frontend conventions: RTL/LTR layout, translation keys, locale date/number/money formatting, mapping error codes to messages | P0.03 | Builds on the contract formats defined here |
| End-customer account history across workspaces | Post-P5 | Must not merge workspace customer records |
