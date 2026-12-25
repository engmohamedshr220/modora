# Feature Specification: Breaks, holidays and scheduled exceptions

**Feature branch** `feat/appointments`  
**Milestone** P4.02  
**Status** Locally verified

## User Scenarios & Testing

### User Story 1 - Record regular breaks

An authorized workspace owner chooses a provider and location and adds split breaks within a week. The owner reloads the breaks and can remove them. A day based on usual hours excludes the portions of recurring breaks inside its working windows.

### User Story 2 - Close or change one date

A workspace owner selects a date in the location's time zone. The owner can close that location for a holiday or close and replace working hours for one provider at the location. Reverting a date to usual hours restores that day's weekly rules. The editor shows the applicable provider hours for the selected date.

### Edge Cases

Overlapping or out-of-range intervals, invalid calendar dates, stale versions, cross-workspace IDs and unentitled callers fail without a change. A location holiday takes precedence over every provider schedule at that location. A custom provider day supplies complete hours for that date, including any split breaks. A recurring break outside the workday removes no hours.

## Requirements

- **FR-001** Store recurring breaks by workspace, provider and location, using the half-open minute rules for weekly hours.
- **FR-002** Store location closures and provider exceptions by local calendar date. Support closed, custom, and inherited provider dates and closed or inherited location dates.
- **FR-003** Resolve effective hours in order: location holiday, provider exception, then weekly hours minus recurring breaks. Return only canonical effective intervals.
- **FR-004** Require exact edit versions and existing session/credential authority, active selection and appointment entitlement. Scope each write to the workspace and record change events transactionally.
- **FR-005** Provide Arabic RTL and English LTR editing in the schedule panel with explicit save, date context, stale reload and validation feedback.

### Key Entities

Provider schedule, recurring break and calendar exception.

## Success Criteria

- **SC-001** An owner creates, reloads and clears a recurring break, a holiday closure and a provider-specific exception through the dashboard.
- **SC-002** Tests verify precedence, scoped resources, entitlement, stale writes, and one transactional event per change.
- **SC-003** OpenAPI matches the served API, and browser checks exercise persistence using the real backend.

## Assumptions

A provider date exception applies to exactly one location. Location holidays close the whole local date. P4.04 converts this effective schedule to slots using location time-zone rules.
