# Feature Specification: Capture Sales Leads

**Feature**: 057-lead-capture (P9.01)  
**Created**: 2026-12-27  
**Status**: Ready for implementation review  
**Input**: Sales workflows in the Modora roadmap and the travel, real estate, creative events, and marketing agency business examples.

## User Scenarios & Testing

### User Story 1 - Capture an inquiry (Priority P1)

An authorized operator records a prospect's name and at least one way to contact them, along with the inquiry source and any relevant context. An integration can record the same information on behalf of its workspace.

**Why this priority**. Operators need a record of an inquiry before anyone can advance the sale.

**Independent test**. Enable CRM, then capture an inquiry in the workspace and open the resulting lead.

1. Given CRM is enabled, when an operator submits a valid inquiry, then exactly one lead is saved, is visible after refresh, and contains the supplied contact details.
2. Given the response is lost, when the same writer retries the same submission with the same attempt reference, then the existing lead reference is returned and the history has one creation entry.
3. Given contact information already appears on a customer or another lead, when an operator captures a separate inquiry, then the existing records remain independent and the new inquiry is stored.

### User Story 2 - Find and correct captured leads (Priority P2)

An operator views and filters leads in their authorized workspace, opens the chosen lead, and corrects contact details without overwriting another operator's edit.

**Why this priority**. A saved inquiry must remain usable and current.

**Independent test**. Seed two pages of leads for a workspace and one for another workspace. Filter and paginate, then have two operators edit the same lead.

1. Given an authorized reader, when they filter by inquiry source or assignment, then the matching leads are displayed page by page in stable order.
2. Given two edits start from the same lead revision, when both writers save, then exactly one revision advances and the other writer is prompted to reload before resubmitting.
3. Given a lead is outside the actor's workspace or organization scope, when that actor lists or opens leads, then they see only visible records and cannot distinguish an out-of-scope reference from a missing one.

### User Story 3 - Assign a lead (Priority P3)

An authorized operator chooses an active teammate who can see the lead. The operator may leave the lead unassigned, replace the assignee, or clear an existing assignment.

**Why this priority**. Making ownership visible helps teams respond to new inquiries.

**Independent test**. Create an inquiry scoped to one department, then select a teammate eligible for that department and verify assignment after refresh.

1. Given an eligible teammate, when a writer assigns the lead, then the assignment is visible after refresh.
2. Given a revoked, cross-workspace, or scope-incompatible membership, when a writer attempts to assign it, then the assignment is rejected without revealing membership data.
3. Given an assignee is later revoked, when a writer opens the lead, then the previous reference remains in the record, and the writer can clear it or select an eligible replacement.

### Edge Cases

- Names with Arabic characters, whitespace-only data, malformed contact data, and removing the final contact method.
- A retry with changed data, a stale update, or an equivalent update that changes no lead fields.
- A revoked session, revoked credential, archived actor scope, disabled module, malformed cursor, or temporary service interruption.
- A Tamil, Arabic, or English lead name retains its Unicode text when rendered from either dashboard language.

## Requirements

### Functional Requirements

- **FR-001**. Authorized workspace operators and integrations must be able to capture a lead with a name, email or phone, a source, and optional notes.
- **FR-002**. A lead must belong to exactly one workspace and optionally to a branch or department. Reads and writes must enforce workspace membership or credential access, role permissions, CRM access, and organization scope.
- **FR-003**. Repeating the same create attempt must return the same lead reference. Reusing an attempt reference for a different inquiry must leave both records unchanged.
- **FR-004**. Authorized users must be able to list leads in stable pages, filter by source and assignment, and open a single visible lead.
- **FR-005**. Authorized writers must be able to correct editable fields from the version they opened. A stale edit must preserve the newer data. An equivalent edit does not advance the revision.
- **FR-006**. A writer must be able to assign or unassign an eligible active teammate. The picker and the write operation must enforce the same eligibility rules.
- **FR-007**. Each successful creation and material edit must leave one private, scoped activity entry and one integration event. Both must exclude contact values, notes, and other free text. A rejected or replayed action must leave no duplicate history or event.
- **FR-008**. Existing customer records and policies must remain independent of lead capture. Matching prospects may represent distinct inquiries.
- **FR-009**. The dashboard must support English and Arabic at mobile and desktop sizes, follow the selected writing direction, and show clear empty, denied, retry, invalid, and stale states.

### Key Entities

- **Lead**. An inquiry with a name, contact details, source, notes, workspace and optional organization scope, optional assignee, revision, and timestamps.
- **Membership**. An active workspace role with optional organization scope. A lead may retain the historical membership reference after revocation.
- **Sales activity**. A private record of a successful lead change, linked to the lead and its actor, with field names when applicable.

## Success Criteria

### Measurable Outcomes

- **SC-001**. One inquiry captured from each supported channel produces one visible lead per channel. Repeating either create attempt produces zero additional leads and zero additional activity entries.
- **SC-002**. A mixed-workspace and mixed-department acceptance fixture exposes zero out-of-scope lead or assignee records, and begins no writes after access is revoked.
- **SC-003**. A two-writer race against one lead revision yields one material edit and one stale result. A bounded, filtered browse traverses its fixture with no repeat or missing matching leads.
- **SC-004**. The capture, detail, filter, edit, and assignment journey is usable in both writing directions at 320 and 1280 CSS pixels without horizontal overflow.
- **SC-005**. For a create, an edit and a forced failure, workspace history and integration events agree on the two committed changes and contain zero supplied contact, notes, or team email values.

## Assumptions

- P3 workspace and customer capabilities already exist. CRM is enabled separately.
- Leads are captured by signed-in workspace operators and authorized integrations. Public intake, bulk import, merge, deletion, pipeline, follow-ups, and a sales activity screen are later work or separate features.
- Sources use a small fixed vocabulary and include a catch-all option. Filters use a source or an assignment selector.
- Branch and department are chosen at capture, with a scoped operator's membership scope as the default. Moving a lead between organization scopes is outside P9.01.
