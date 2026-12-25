# Location-time appointment availability

**Branch** `feat/appointments`  
**Milestone** P4.04  
**Status** Locally verified

## Scenarios

1. An entitled owner browses active appointment offerings, picks one and selects a calendar date in the location's time zone. The dashboard shows available start and end times with the location zone and explicit offsets.
2. The same authorized credential receives the same available instants. A foreign, inactive, unassigned or capacity offering cannot be inspected.
3. A location holiday, provider exception, recurring break, buffer or existing reservation changes the returned slots. An active request reserves a slot through its approval deadline. A provider's simultaneous work at another location affects the result.
4. On a daylight-saving transition, nonexistent clock readings are absent and repeated clock times have distinct offsets. Duration and buffers use elapsed minutes.

## Requirements

- **FR-001** Supply a bounded page of available-to-query active appointment offerings and a single-day location-time slot query.
- **FR-002** Apply effective Catalog schedules, Booking buffer policy, eligibility, approved tenant access and future-only scheduling in the query.
- **FR-003** Subtract occupied half-open intervals at all locations for the same provider in the same workspace. Active requested, confirmed and checked-in appointments participate. Expired or terminal reservations do not.
- **FR-004** Preserve timezone offsets and elapsed duration across clock transitions. Return no customer details. Reserve only in the later atomic write path.
- **FR-005** Provide accessible Arabic RTL and English LTR lookup with local date, timezone, offsets, bounded next/previous offering pages and recoverable errors.

## Success criteria

- **SC-001** Browser and API return the same published response values through a private real staging session.
- **SC-002** Pure and PostgreSQL checks prove gaps, folds, elapsed time, custom hours, buffers, occupancy, expiry, tenant isolation and access scopes.
- **SC-003** OpenAPI and staging match the query contract.
