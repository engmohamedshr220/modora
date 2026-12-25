# Feature Specification: Weekly provider hours

**Feature branch**: `feat/appointments`  
**Milestone**: P4.01  
**Status**: Locally verified

## User Scenarios & Testing

### User Story 1 - Maintain weekly hours (Priority: P1)

A workspace owner selects an assigned provider and location and edits the recurring working intervals in the location's time zone. Owners can read and save the same hours through authorized workspace credentials.

1. Given an eligible pair with no schedule, opening it shows a closed week and the location's time zone.
2. Given split Monday hours, saving and reopening shows both intervals in order. Unlisted days stay closed.
3. Given invalid or overlapping intervals, saving reports validation errors and preserves the existing schedule.
4. Given simultaneous edits to the same version, at most one change succeeds. A stale edit asks the owner to reload.
5. Given a foreign provider or location, an inactive pair, or no active assignment, the API returns the same 404 as an unknown pair.
6. Given an otherwise eligible workspace without appointment booking access, the API refuses the operation.

### Edge Cases

Adjacent half-open intervals are valid. Overnight hours are entered as two same-day intervals. Midnight at the end of a day is represented by minute 1440. Saving the same canonical week leaves its version and event count unchanged.

## Requirements

- **FR-001** Store one recurring week per workspace, provider and location. Require at least one assignment joining the active provider and location through an active service.
- **FR-002** Accept up to eight half-open intervals per ISO weekday at minute precision. Reject invalid bounds, overlapping ranges and extra fields. Return intervals in weekday and start order.
- **FR-003** Require the current version for writes and serialize edits with catalog mutations. A committed change records one `schedule.updated` event.
- **FR-004** Authenticate browser and credential clients, enforce owner permissions or credential scopes and appointment entitlement, and scope all resource lookups to the authenticated workspace.
- **FR-005** Provide bilingual dashboard editing with Arabic RTL and English LTR, accessible form controls, time zone context, and stale edit recovery.

### Key Entities

Weekly schedule, provider, location, service assignment, workspace entitlement and event.

## Success Criteria

- **SC-001** A browser owner creates, reloads, and closes a split day in both locale directions.
- **SC-002** Contract tests prove validation, tenant isolation, authority, credential access, concurrent edits, and one transactional event per change.
- **SC-003** OpenAPI and the private staging proxy serve the same contract as the application.

## Assumptions

Date-specific overrides, booking policy, and availability are subsequent roadmap slices. Only explicit grants enable this capability.
