# Atomic exclusive appointment reservation

**Branch** `feat/appointments`  
**Milestone** P4.05  
**Status** Locally verified

## Scenarios

1. A workspace operator or scoped credential reserves an offered slot against an existing active customer. The API returns the confirmed appointment and its version. A subsequent authorized detail read returns the stored appointment.
2. Two requests compete for overlapping buffered intervals for one provider across any locations in a workspace. PostgreSQL commits exactly one. The other returns a conflict and has no side effects.
3. A caller repeats the identical operation with its idempotency key after a lost response. It receives the original result. A changed request with that key is rejected.
4. A schedule, buffer, eligibility or live-occupancy change after an availability query prevents a stale appointment. Foreign records remain concealed.

## Requirements

- **FR-001** Add an operator reservation endpoint with active assignment and same-workspace customer validation and an authorized detail read.
- **FR-002** Resolve the requested instant against the location's quarter-hour grid. Recheck current schedule, duration, buffers and occupancy while holding the workspace lock. Preserve buffered bounds captured at commit.
- **FR-003** Require a durable, caller-scoped idempotency key. Persist the appointment, response record and `appointment.created` exactly once in one transaction. Any failure rolls back all three.
- **FR-004** Enforce workspace permissions or credential scopes, current session or credential authority and `appointment_booking`. Keep personal information out of appointment events and conflict details.
- **FR-005** Confirm that the existing availability dashboard reflects the committed reservation on refresh. P4.06 adds the interactive dashboard capture form.

## Success criteria

- **SC-001** Independent PostgreSQL connections using session and credential channels race. Exactly one reservation and one creation event commit.
- **SC-002** Tests prove idempotent replay, mismatched keys, interval boundaries, no stale double-booking, rollback and tenant isolation.
- **SC-003** The served API, OpenAPI and real staging agree. A slot booked through the API no longer appears in the existing dashboard.
