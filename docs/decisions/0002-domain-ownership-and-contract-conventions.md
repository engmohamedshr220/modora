# ADR 0002: Domain ownership, contract conventions and the integrations module

- **Status:** Accepted
- **Date:** 2026-12-21

## Context

Modora's initial domain baseline (P0.01) defines the shared vocabulary, module ownership, initial entity relationship map and contract conventions that all P1+ features build on. Several research decisions (R2–R5, R8, R13, R17, R19) needed a single ADR that cites them, because every published section of `docs/domain-model.md` and `docs/contract-conventions.md` references them:

- R2 assigns module ownership for concepts missing from the planned layout, including a new `integrations` module.
- R3 separates Provider identity from Membership.
- R4 separates Location (place of delivery) from Branch (organizational access scope).
- R5 fixes workspace ownership as a unique User→Workspace fact.
- R8 resolves workspace context from caller credentials rather than from a path segment or hidden session state.
- R13 chooses a transactional outbox (Event row written in the business transaction, delivered after commit).
- R17 names event types as `<resource>.<past_tense_verb>` and replaces the roadmap's proposed `booking.*` / `contact.*` names with `appointment.*`, `capacity_booking.*` and `customer.*`.
- R19 places the React dashboard in root `frontend/` consuming the same `/v1` API as external clients.

## Decision

1. **Module ownership (R2):** `catalog` owns Location, Service, Provider, Provider Assignment, Schedule (including exceptions), Resource and Professional Profile. `booking` owns Appointment, Occurrence, Capacity Booking and Participant. A new **`integrations`** module owns API Credential, Webhook Endpoint, Event, Webhook Delivery and its attempts. Audit history ownership is deferred to P1.08.
2. **Provider vs Membership (R3):** A Provider is a workspace-scoped scheduling identity that may optionally link to one active Membership in the same workspace. The solo owner is both the owner Membership and the first Provider.
3. **Location vs Branch (R4):** A Location is a physical or virtual place where services are delivered, required for appointments, owned by `catalog`. A Branch is an optional organizational access scope owned by `workspaces`. A Location may reference at most one Branch for scoped access; a solo business may have many Locations and zero Branches.
4. **Ownership and membership (R5):** `Workspace.owner` references a User and is unique, enforcing at most one owned workspace per user. The owner also receives a Membership with the `owner` role so permission resolution is uniform; ownership changes only through an explicit transfer.
5. **Workspace context resolution (R8):** Workspace operations use the workspace bound to an API credential, the dashboard's `Modora-Workspace: <workspace_id>` header checked against active membership, or a published profile under `/v1/public/…`. All channels use the same workspace services. Provisioning is a platform operation authorized by the user's session and platform eligibility checks. It scopes idempotency to the user before and after workspace creation.
6. **Transactional outbox (R13):** The owning service records one immutable Event via `integrations.record_event` for each business transition in the same transaction. A single commit can include multiple transitions and their events. A rollback persists none. After commit, a worker sends to each authorized subscription. Each send is an attempt on the delivery for that event and endpoint.
7. **Event naming (R17):** Event types are `<resource>.<past_tense_verb>` using the singular API resource name: `appointment.*`, `capacity_booking.*`, `customer.*`. This replaces the roadmap's proposed `booking.*`, `contact.*`, `hold.*` and `invoice.issued` names in the contract coverage table.
8. **Frontend (R19):** The React (TypeScript, Vite, React Query) dashboard lives in root `frontend/` as a client of the same `/v1` API, with no private backend endpoints and no business rules.

## Consequences

- Every domain module calls `integrations.record_event` inside its transaction for business transitions; no module owns events directly, avoiding duplicated delivery logic.
- Workspace isolation is enforced at the API layer (actor → workspace → effective authority) and every tenant-owned row carries a non-null workspace reference; out-of-scope records are reported as not found.
- A solo professional can run the full pilot without branches, departments or clinical data, matching FR-010 and `BUSINESS_EXAMPLES.md`.
- The UI and integrations share one contract set, so every dashboard action is also available through a documented external API with signed events.
- Decisions R2, R3, R4, R8, R13, R17 and R19 remain citable by later features; open decisions (research.md §Open decisions) are owned by named later features.

## Alternatives considered

- Putting events and credentials in `workspaces`: rejected because it mixes tenant administration with delivery mechanics (R2).
- Provider = Membership: rejected because it forces accounts on non-users and couples access revocation with booking history (R3).
- Treating branch and location as the same thing: rejected because it forces solo users to create organizational structure and breaks virtual locations (R4).
- Deriving ownership from a Membership role: rejected because uniqueness across a role value is harder to constrain (R5).
- A workspace ID in every URL path (`/v1/workspaces/{id}/…`): rejected because it duplicates information for credential-bound clients and contradicts `/v1/workspaces/current` (R8).
- `transaction.on_commit` dispatch without a persisted record: rejected because events are lost on crash and cannot be replayed; a message broker is unnecessary infrastructure (R13).
- Keeping `booking.*` as an umbrella event family: rejected because it collapses appointment and capacity booking lifecycles that the glossary must distinguish (R17).
- Django templates or a separate frontend-only API: rejected because the stack specifies React and every channel must use the same `/v1` services (R19).
