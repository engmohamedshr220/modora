# Appointment booking policies and buffers

**Branch** `feat/appointments`  
**Milestone** P4.03  
**Status** Locally verified

## User scenarios and acceptance

1. An entitled workspace owner views the starter policy, updates workspace buffers and public policy controls, and sees the saved values on reload.
2. Before enabling public booking, the owner explicitly enters a public change cutoff and, for manual approval, the request deadline. Public booking starts disabled and approval required.
3. The owner sets a buffer override for one active appointment service, sees the resolved values, and restores inheritance. Other services keep using workspace defaults.
4. Session and appropriately scoped credential clients edit the same records. A stale write, foreign service, disabled entitlement, invalid value or capacity service cannot change policy or emit an event.

## Requirements

- **FR-001** Allow independent before/after buffers at workspace level and per appointment service. Without an override, use workspace defaults.
- **FR-002** Store public enablement, approval mode, optional approval timeout and the shared public cancellation/reschedule cutoff. Require valid values when enabling their use.
- **FR-003** Supply pure rules for buffered occupancy bounds, pending deadline capped at appointment start, and public cutoff eligibility. Booking creation and lifecycle consume these rules in subsequent slices.
- **FR-004** Enforce scoped owner or policy credential authority, appointment entitlement, exact write version, and transactional change events. No-op updates preserve state.
- **FR-005** Provide bilingual EN/LTR and AR/RTL editing of the complete policy and service overrides with numeric units, inline errors and stale reload.

## Success criteria

- **SC-001** A real dashboard owner saves and reloads workspace and service settings, then clears the override and sees inherited values.
- **SC-002** Tests cover default safety, valid and invalid boundary inputs, tenant isolation, authority, stale changes, rollback and events.
- **SC-003** Live API, OpenAPI and the staging proxy serve the same typed contract.

## Assumptions

The clinic starter disables public booking and requires approval. The owner supplies approval and public cutoff values. No payment holds are involved. The P3 customer identity policy stays authoritative for public bookings.
