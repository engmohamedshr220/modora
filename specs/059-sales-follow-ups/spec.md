# Feature Specification — Assign Sales Follow-ups (P9.03)

**Feature ID** `059-sales-follow-ups`  
**Created** 2026-12-27  
**Status** Ready for planning  
**Input** P9.03 “Assign follow-ups” in the [roadmap](../../docs/roadmap.md#p9--sales-workflows).

## Clarifications

No material product ambiguity blocks planning. The CRM business examples call for assigned follow-ups and overdue work, while P9.01 and P9.02 reserve follow-up assignment for P9.03. This specification therefore attaches work to a deal and excludes scheduled reminder delivery, which belongs to the separately configured notifications capability. Workspace membership roles and branch/department scopes remain the source of assignee eligibility.

## User Scenarios & Testing

### User Story 1 — Assign the next action on a deal (Priority P1)

A workspace owner or receptionist opens a visible deal, chooses a staff member and a due time, and records a short instruction such as “Call about the proposal.”

**Why this priority** The team can record who owns the next action and when it is due.

**Independent test** Create a follow-up from a visible deal, reload it, and verify its title, assignee, due instant, and open status.

1. **Given** a visible deal in an active organization scope and a staff member who can work in that scope, **when** an authorized operator submits the title, assignee and deadline, **then** one open follow-up appears on the deal.
2. **Given** an assignee who has left the workspace or cannot see the deal's scope, **when** an operator submits that selection, **then** the system rejects it without creating a follow-up or disclosing the other membership's details.
3. **Given** the first request committed and its response was lost, **when** the operator retries the same attempt, **then** they receive the original acknowledgment and the deal still has one follow-up for that attempt.

### User Story 2 — Find due work (Priority P1)

A workspace operator opens the follow-up queue, puts their assignments first by choosing “Assigned to me,” and can distinguish overdue, upcoming, and resolved work.

**Why this priority** Assigned actions remain visible as the team handles several deals.

**Independent test** Seed more than two pages of follow-ups across scopes, deadlines and statuses. Verify the queue, “Assigned to me,” and the selected deal's list show only authorized results in the expected order.

1. **Given** visible follow-ups with different deadlines, **when** an operator opens the queue, **then** open work appears earliest due first and open items due at or before the current instant are marked overdue.
2. **Given** visible and hidden work, **when** an operator opens the queue, narrows it to “Assigned to me,” or opens one deal's follow-ups, **then** results respect their current permissions, assignment filter and organization scope.
3. **Given** the workspace uses Arabic and a viewport of 320px, **when** an operator navigates and pages the queue by keyboard, **then** the interface reads right-to-left, shows localized states and dates, and exposes the same allowed actions as English.

### User Story 3 — Maintain and resolve an assignment (Priority P1)

An owner or receptionist can correct a title, move the due time, hand off open work, or cancel it. The assigned staff member can complete it where their permissions and scope allow.

**Why this priority** The queue stays current as the next action changes or finishes.

**Independent test** Update and resolve seeded open follow-ups. Compare the returned state and private history after a stale edit and an overlapping resolution attempt.

1. **Given** an open follow-up, **when** an authorized operator reschedules or reassigns it, **then** the changes appear on that same follow-up, and earlier assignment actions remain recorded in deal history.
2. **Given** a provider assigned to a visible open follow-up, **when** they mark it complete, **then** the item leaves the open queue and remains visible as completed. A provider viewing someone else's item has read access only.
3. **Given** two callers act on the same version, **when** one resolves the item first, **then** the other gets a stale-version message and the system records one resolution.
4. **Given** the assignee becomes unavailable, **when** an operator views the open item, **then** its original assignment is retained, its unavailable state is visible, and an eligible replacement may be chosen where the deal's organization scope is active.

### Edge Cases

- A deal can have several follow-ups. A retry of one creation attempt represents that same action. A new attempt can create a separate action even with identical content.
- Deal stage changes, including Won or Lost, leave follow-ups intact. Operators may arrange post-outcome actions.
- Archived organizational units remain part of history. An operator whose current scope still covers an archived deal may read and resolve existing work. New assignments require active organizational scope.
- Workspace time zone changes affect how saved deadlines display. The saved instant stays fixed. An ambiguous or nonexistent local time at a clock change requires the operator to select another time in the dashboard.
- A revoked or rescoping membership loses access according to its current authority. Replays also require current authorization. The dashboard drops previously loaded private data upon an authority or entitlement denial.

## Requirements

### Functional Requirements

- **FR-001** — The CRM module MUST let an authorized workspace owner, receptionist, or explicitly granted integration create an open follow-up from a visible deal. Title, assignee and due instant are required. The source deal and its organizational scope stay fixed.
- **FR-002** — The system MUST offer a bounded selection of active, eligible memberships who can perform the action in the deal's scope, and verify the selected member at the time of assignment or reassignment. A user or membership in another workspace is ineligible.
- **FR-003** — The system MUST preserve the due instant, show it in the current workspace time zone, and classify an open item as overdue at or after that instant. Ambiguous or skipped wall times MUST be rejected or avoided in the dashboard with an actionable message.
- **FR-004** — The system MUST provide private follow-up detail and a paged, earliest-due-first queue, with status and deal filters and a way for staff to see only their assignments. The selected deal MUST surface its own follow-ups. In an unchanged result set, paging MUST return every authorized match once.
- **FR-005** — The system MUST let authorized writers edit an open title, reassign, reschedule, complete, or cancel. Providers MAY complete their own visible items and otherwise have read access. Completed and cancelled items MUST remain readable with their resolved status and time. Terminal items cannot be edited or reopened.
- **FR-006** — The system MUST enforce CRM entitlement, explicit operation permission, workspace and organization scope for reads, writes, and replays. Inaccessible IDs MUST be indistinguishable from absent ones for otherwise authorized callers. Loss of authority MUST also close or clear private dashboard content and ignore late responses from the former context.
- **FR-007** — The system MUST preserve successful retry acknowledgments, reject reuse of an attempt identity with a different request, and guard edits and resolutions against stale versions. A rejected, repeated, or unchanged action MUST produce zero duplicate state changes, history entries or notifications to authorized integrations.
- **FR-008** — A committed material follow-up change MUST create one private activity entry on the deal, one workspace audit record and one transactional integration event. They record the action and technical identity without titles, contact data, assignee details or due times. If any recording fails, the follow-up change MUST fail with it.
- **FR-009** — The dashboard MUST support English LTR and Arabic RTL, including assignment, filters, edits, resolution and recovery states. Selection, paging, submission and conflict recovery MUST work with a keyboard at 320px and 1280px.
- **FR-010** — The system MUST keep the original follow-up and assignee identity when the assignee is revoked or moves outside the deal's scope. An open item with an ineligible assignee MUST be distinguishable from an actionable assignment. Assignment or status changes MUST leave the deal, lead and booking records unchanged.

### Key Entities

- **Follow-up** — One next action on a deal, with a required staff assignment, title, due instant, current lifecycle status, and revision. One deal can have many follow-ups.
- **Deal activity** — The existing private timeline, extended with technical follow-up actions for the associated deal.
- **Assignee** — The workspace staff membership responsible for an action. Current eligibility is resolved against its workspace, role and organization scope.

## Success Criteria

- **SC-001** — Complete a synthetic lead-to-deal-to-follow-up workflow, then hand off and complete the follow-up. The final status and three ordered follow-up activities are visible to the authorized operator.
- **SC-002** — Traverse at least three pages of unchanged queue results with tied deadlines and mixed scopes. Every authorized matching record appears once in order and no excluded record appears.
- **SC-003** — In concurrent assignment retry and competing resolution tests, observe one record for one creation attempt and one winning resolution. Each committed material action has exactly one activity entry, audit record and event. A failed, stale or replayed attempt adds none.
- **SC-004** — Across owner, receptionist, provider, and explicitly granted integration cases, every allowed operation succeeds and no hidden item, assignee, cursor or activity is revealed to an unauthorized actor. Revocation and entitlement loss also suppress cached and in-flight dashboard data.
- **SC-005** — Complete assignment, queue review, and completion using the keyboard in both supported languages at 320px and 1280px. Verify the overdue boundary, a workspace time zone change, and rejection of both kinds of clock-change ambiguity.

## Assumptions and Scope

- P9.01 lead capture, P9.02 deals and private deal history, and P6 workspace membership scoping are available.
- Follow-ups in this slice start from a deal. Lead-only tasks, shared task boards, recurrence, notification delivery, calendar sync, automated reassignment, bulk operations, and permanent deletion are outside P9.03.
- The business examples support visible deadlines and overdue work. Scheduled reminders depend on separately configurable tasks or notifications. P9.03 uses the established CRM entitlement and requires neither module.
- There is no new staff role. Assignment requires a current owner, receptionist, or provider membership. Assignees stay recorded when inactive for continuity.
- An already-due deadline can be recorded explicitly. The overdue state is calculated from the saved deadline and current time.
