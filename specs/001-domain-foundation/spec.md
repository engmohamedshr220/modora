# Feature Specification: Domain Vocabulary and Ownership Boundaries

**Feature Branch**: `001-domain-foundation`\
**Created**: 2026-12-21\
**Status**: Implemented
**Input**: User description: "Read the docs and start make the first spec" (Roadmap feature P0.01)

## User Scenarios & Testing

### User Story 1 - Agree on business terms (Priority: P1)

As the product and engineering team, we need one shared vocabulary for Modora’s core business concepts so that customer-facing behavior and developer contracts describe the same things.

**Why this priority**: Every later feature depends on clear terms. The first production scenario is a solo professional managing appointments, so the vocabulary must cover that flow without limiting the platform to clinics.

**Independent Test**: A reviewer can use the glossary to explain the solo clinic setup and distinguish a customer, booking, service, provider, location, and workspace without conflicting definitions.

**Acceptance Scenarios**:

1. **Given** a solo professional configures a clinic, **When** the team describes the business, **Then** the professional’s workspace, clinic location, offered service, provider, customer, and appointment each have a distinct agreed meaning.
2. **Given** the platform supports both time-slot appointments and finite-capacity sessions, **When** the team describes a reservation, **Then** the vocabulary distinguishes an appointment from a capacity booking and from a payment.
3. **Given** an external client reads a domain contract, **When** it refers to a business concept, **Then** it uses the same meaning and lifecycle terms as the product.

### User Story 2 - Establish ownership and access boundaries (Priority: P1)

As a workspace owner, I need each business record to have a clear owner and access scope so that staff and integrations can only act on records they are authorized to use.

**Why this priority**: Tenant boundaries must be established before any protected feature is built. Incorrect ownership can expose customer or business data across workspaces.

**Independent Test**: For each concept in the initial entity map, a reviewer can identify its owning workspace, optional narrower branch or department scope, and the actor classes permitted to access it.

**Acceptance Scenarios**:

1. **Given** two separate workspaces have records with similar identifiers, **When** an owner or authorized integration requests a record, **Then** the record is resolved only inside the authorized workspace.
2. **Given** a workspace has multiple branches or departments, **When** a staff member has limited scope, **Then** the entity map identifies which records may be restricted to that branch or department.
3. **Given** a provider works across locations or workspaces, **When** shared availability is considered, **Then** the boundary requires explicit authorization and does not expose another workspace’s customer or booking details.

### User Story 3 - Align the first domain map and contract conventions (Priority: P1)

As a feature team, we need an initial relationship map and shared contract rules so that future specs can define consistent operations, errors, state changes, and events.

**Why this priority**: The roadmap requires each feature to specify UI actions, external operations, scopes, and event schemas together. Shared conventions prevent incompatible contracts as the product grows.

**Independent Test**: A reviewer can trace the solo appointment scenario through the proposed entities and confirm that an operation, a state change, and its event can be described without ambiguity or violating ownership boundaries.

**Acceptance Scenarios**:

1. **Given** an owner configures a location, service, and provider, **When** the initial relationship map is reviewed, **Then** the relationships required to offer an appointment are represented and no clinical record is implied.
2. **Given** a booking is created or changed, **When** the contract is described, **Then** it identifies the actor scope, affected entity, valid transition, failure response, and corresponding event behavior.
3. **Given** a business change fails, **When** the contract is reviewed, **Then** it defines that no partial business change or success event is reported.

### Edge Cases

- A user may own at most one workspace while also being a member of other workspaces; ownership and membership must remain distinct concepts.
- A workspace may begin with one location and later add branches or departments without changing the meaning of the workspace.
- A customer may have separate records in different workspaces; customer identity must not be globally unique or merged across tenants.
- A customer may make multiple legitimate bookings; repeat business is distinct from duplicate request protection.
- Appointment availability and finite-capacity inventory follow different reservation rules and must not be collapsed into one generic booking concept.
- Payment may remain pending, fail, or settle after a booking changes; payment state must not itself imply a booking state.
- A failed change must not produce an event that represents a committed change.
- Public profile information and private workspace records have different visibility and must be identified separately.

## Requirements

### Functional Requirements

- **FR-001**: The project MUST define a glossary for the concepts needed by the first production scenario and the shared platform, including user, workspace, membership, branch, department, role, entitlement, professional profile, location, service, provider, customer, appointment, capacity booking, resource, payment, billing record, API credential, event, and webhook delivery.
- **FR-002**: The glossary MUST distinguish concepts with different business lifecycles, including workspace ownership versus membership, role versus entitlement, customer versus booking participant, appointment versus capacity booking, booking versus payment, and event versus delivery attempt.
- **FR-003**: The project MUST define an initial entity relationship map that supports a solo professional offering administrative appointments at one or more locations, while leaving room for staff, departments, resources, and finite-capacity offerings.
- **FR-004**: The entity map MUST state the owning workspace for each tenant-owned concept and identify when branch or department scope may further restrict access.
- **FR-005**: Every tenant-owned record, read, cache entry, background task, media access, and external credential MUST be scoped to an authorized workspace; narrower branch or department authorization MUST be applied where applicable.
- **FR-006**: The ownership model MUST allow a person to own no more than one workspace while being a member of other workspaces without transferring ownership implicitly.
- **FR-007**: The project MUST define the access actors and authority boundaries for workspace owners, members, public visitors, and external clients using workspace credentials.
- **FR-008**: The project MUST establish contract conventions for operations and events, including actor scope, stable identifiers, request and response meaning, pagination where collections are returned, error categories, state transitions, event identity/version, and delivery outcome semantics.
- **FR-009**: The contract conventions MUST require business state changes to be reflected consistently across product actions and external operations, and events MUST describe committed changes only.
- **FR-010**: The initial relationship map and contract conventions MUST support the solo professional/clinic example using administrative data only; diagnosis, medical records, and clinical decision support are out of scope.
- **FR-011**: The deliverables MUST identify assumptions, dependencies, and unresolved business choices that later feature specifications must settle before implementing affected behavior.
- **FR-012**: This feature MUST define the initial domain and contract boundaries without specifying application code, infrastructure setup, detailed endpoint payloads, or the full behavior of later product features.

### Key Entities

- **User**: An individual account that can own a workspace or hold memberships in workspaces.
- **Workspace**: The tenant and primary ownership boundary for a business and its records.
- **Membership**: A user’s relationship to a workspace, with a role and optional branch or department scope.
- **Branch / Department**: Optional organizational subdivisions used to scope people, operations, and records within a workspace.
- **Role / Entitlement**: The authority granted to a member and the workspace’s enabled capabilities or limits; these are separate decisions.
- **Professional Profile**: Public-facing identity and information that a workspace may publish.
- **Location**: A physical or virtual place at which a service or provider may be available.
- **Service**: An offering with business-defined details such as duration and price where relevant.
- **Provider**: A person eligible to deliver one or more services at authorized locations.
- **Customer**: A workspace-scoped contact or booking customer; matching and repeat policies are workspace-configurable.
- **Appointment**: A time interval reservation subject to provider, location, resource, and availability rules.
- **Capacity Booking**: A reservation of a quantity from a scheduled offering with finite inventory.
- **Resource**: An exclusive bookable asset, such as a room or equipment, that can constrain a reservation.
- **Payment / Billing Record**: Payment tracks settlement with a provider; billing records state amounts due or issued. Neither substitutes for booking state.
- **API Credential**: A revocable external-client identity with workspace scope and declared permissions.
- **Event / Webhook Delivery**: An event records a committed domain change; a delivery tracks attempts to deliver that event to an authorized destination.

## Success Criteria

### Measurable Outcomes

- **SC-001**: Reviewers can classify 100% of concepts in the initial entity map by owning workspace and applicable narrower scope without an undefined owner.
- **SC-002**: Reviewers can distinguish all six lifecycle pairs listed in FR-002 using the glossary, with no conflicting definitions found in the reviewed source documents.
- **SC-003**: The solo clinic appointment flow can be traced from workspace setup through service/location/provider to customer appointment using the initial relationship map, with no diagnosis or medical record required.
- **SC-004**: A reviewer can apply the contract conventions to one successful and one failed business change and determine actor scope, expected state result, error outcome, and event outcome in both cases.
- **SC-005**: The roadmap’s first feature is ready for detailed planning when its vocabulary, ownership map, contract conventions, assumptions, and follow-up decisions are documented and internally consistent.

## Assumptions

- The initial product scenario is the roadmap’s solo professional appointment workflow, validated with a private clinic using administrative data only.
- A workspace is the tenant boundary; branches and departments are optional narrower scopes, not separate tenants.
- A person can own at most one workspace and can separately join other workspaces as a member.
- The initial map is conceptual and records domain responsibilities and relationships, not final database fields or endpoint payloads.
- Exact authentication, role matrices, retention periods, customer matching choices, booking approval rules, and API/event schemas are decided in the feature that needs them.
- All business examples that become available must eventually be usable through both the product and a documented external API with signed events, as stated in the roadmap.

## Dependencies

- Product vocabulary and business examples in `BUSINESS_EXAMPLES.md`.
- Tenant, booking, payment, idempotency, security, and architecture constraints in `MODORA_CODING_RESTRICTIONS.md` and `docs/architecture.md`.
- P0.02 runtime and P0.03/P0.04 delivery work depend on this baseline; P1 and later product features use its vocabulary and boundaries.
