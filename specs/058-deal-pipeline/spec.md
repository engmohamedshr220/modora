# Feature Specification: Move Deals Through a Pipeline

**Feature**: 058-deal-pipeline (P9.02)  
**Created**: 2026-12-27  
**Status**: Ready for implementation  
**Input**: P9.02 Sales workflows, Modora CRM blueprint, and the travel, real estate, creative events, and marketing agency business examples.

## User Scenarios & Testing

### User Story 1 — Convert a lead into a deal (Priority P1)

An authorized sales operator converts a visible lead into a deal. The deal retains the lead's workspace and organizational scope, and the lead remains available.

**Independent test**: Convert one scoped lead, reload the lead and deal, and verify a single linked deal in the first active pipeline stage.

1. Given CRM is enabled and a visible lead has no deal, when an authorized writer submits a title, then one deal and one creation history entry exist in the first active open stage.
2. Given the response is lost, when the same caller retries with the same idempotency key and request, then the original receipt is returned without another deal, history entry, audit record, or event.
3. Given the lead already has a deal, when another key attempts conversion, then the request returns a conflict without changing either record.
4. Given a lead is scoped to a branch and department, when it is converted, then the deal inherits both references and callers outside that scope cannot list, read, or convert it.
5. Given a reader can access the lead but cannot write deals, when they open it, then they can see the linked deal reference and detail; conversion is denied.

### User Story 2 — Browse and progress deals (Priority P1)

Sales staff browse deals in their authorized scope, move an open deal to an active open stage or a terminal outcome, and inspect the private activity history.

**Independent test**: Browse multiple pages, move one deal forward and backward, then verify its version and newest-first history from another authorized session.

1. Given visible deals in multiple stages, when a reader filters and paginates, then each matching deal appears once in stable chronological order and no other workspace or scope appears.
2. Given an open deal at a current revision, when a writer moves it to any active open stage, Won, or Lost, then the stage, revision, activity, audit, and event change together.
3. Given two writers move the same deal from the same revision, when both requests race, then one move is committed and the stale request cannot add a second movement.
4. Given a deal is Won or Lost, when a writer requests another stage, then the terminal outcome remains unchanged. Repeating its current stage at its current revision is a no-op.
5. Given a visible deal has multiple history entries, when an authorized reader requests history pages, then entries are newest first and contain stage codes, times, and technical actor references without lead contact data or title.

### User Story 3 — Configure the workspace pipeline (Priority P2)

The workspace owner configures the ordered open stages and their English and Arabic labels. The same workspace configuration is used by all staff, while each workspace remains independent.

**Independent test**: Add an open stage with both labels, reorder it, move a deal into it, attempt to archive it while occupied, then move the deal out and archive and restore the stage.

1. Given an entitled workspace without saved configuration, when an operator reads the pipeline, then the defaults are Qualified, Proposal, and Negotiation followed by distinct Won and Lost outcomes.
2. Given the owner submits a valid current pipeline revision, when they add, rename, reorder, archive, or restore an open stage, then the new configuration is visible to the team after refresh.
3. Given an active open stage contains deals, when the owner tries to archive it, then the request identifies the occupied stage and changes nothing. After its deals are moved, archival succeeds; historical references remain readable and the stage can be restored.
4. Given the owner submits a configuration based on an old revision, when another update has already committed, then the stale configuration is rejected and no stage changes are applied.
5. Given an owner configures Arabic and English labels, when staff switch dashboard language, then the matching label is shown and layout direction follows the selected language.

## Edge Cases

- Conversion of a lead with an archived branch or department is rejected. Existing visible deals remain readable and movable when their scope is later archived.
- A concurrent conversion of one lead through member and Bearer channels must not create two deals.
- Revoked sessions, credentials, memberships, disabled CRM, revoked entitlement, and cross-workspace IDs never recover authority through retries or cached dashboard state.
- The last active open stage cannot be archived; Won and Lost cannot be archived, renamed, removed, or reordered as open stages.
- An unknown stage code, malformed revision, cross-context cursor, duplicate stage code, invalid bilingual label, and occupied-stage archival return bounded validation/conflict responses without partial writes.
- Failure while saving the deal, activity, audit, outbox event, or idempotency receipt rolls back the operation. Dependency outages return a retryable unavailable response.
- Arabic text, bidirectional labels, keyboard navigation, narrow screens, empty states, denied access, and stale requests remain usable and private.

## Requirements

### Functional Requirements

- **FR-001**: An authorized writer MUST be able to create one deal from a visible lead with a trimmed, nonempty title of at most 160 characters. The lead remains unchanged and linked, and the deal inherits its workspace, branch, department, and assignee references.
- **FR-002**: Every deal, pipeline, and activity operation MUST enforce the CRM entitlement, current workspace authority, RBAC, and fail-closed organization scope on the server. Owners and receptionists may create and move deals; providers may read deals they can see. Pipeline editing is restricted to the workspace owner or an active workspace credential explicitly delegated pipeline write access by the owner. Bearer callers MUST use explicit deal read/write scopes for deal operations.
- **FR-003**: Each lead MUST have at most one deal. Conversion MUST use caller-scoped durable idempotency and a database uniqueness constraint so same-key retries return the same receipt and concurrent or distinct-key attempts cannot create a second deal. Current authority and visibility are rechecked before returning a replay.
- **FR-004**: Authorized readers MUST be able to read the workspace pipeline, browse deals with a bounded stable cursor and optional stage filter, read deal detail, see a linked deal from lead detail, and read bounded deal activity pages.
- **FR-005**: A writer MUST be able to move a deal from an active open stage to any active open stage or either terminal outcome. A closed deal cannot move to another stage. A current-stage request at the current revision is a no-op. Stale writes MUST fail before changing state or recording history.
- **FR-006**: The CRM MUST record one private deal activity at creation and one for every material stage movement, with deal ID, from/to stage codes, occurrence time, and technical actor reference. Activity MUST be workspace- and organization-scoped and readable only by callers who can read the deal.
- **FR-007**: Each workspace MUST have one independently versioned pipeline. The default configuration has the ordered open stages `qualified`, `proposal`, `negotiation` and terminal `won` and `lost`. With pipeline write access, callers may add an open stage with a stable unique code and English and Arabic labels, rename or reorder active stages, and archive or restore open stages. Codes are never reused. At least one active open stage and both fixed terminal outcomes MUST remain. An occupied stage cannot be archived. A pipeline holds at most 50 open stages, including archived stages.
- **FR-008**: Deal creation, material movement, and pipeline configuration changes MUST use short atomic transactions with the state, activity where applicable, allowlisted audit record, integration outbox event, and idempotency result committed together. Events and audit metadata MUST contain technical IDs, version, stage codes, and changed field names only; never title, contact data, notes, email, or configurable labels. Replays, rejected mutations, and no-ops add no duplicate activity, audit, or event.
- **FR-009**: The dashboard MUST support conversion from lead detail, pipeline browsing and filtering, deal detail, stage movement, paginated activity, and owner stage configuration in Arabic and English with RTL/LTR, keyboard operation, and 320px and 1280px layouts. It MUST clear private cached state after denial and ignore superseded requests after access or scope changes.
- **FR-010**: Collection and history reads MUST be bounded and avoid N+1 queries. All API reads and writes MUST use shared admission controls, private cache headers, request IDs, localized problem responses, and safe retry or conflict guidance.

### Key Entities

- **Pipeline**: One workspace-owned ordered configuration with a monotonically increasing revision.
- **Pipeline stage**: A workspace-owned stable code, English and Arabic labels, open or terminal kind, order for open stages, and active or archived state. Won and Lost are fixed terminal codes.
- **Deal**: One opportunity linked to exactly one lead, with an immutable workspace and organization scope, title, current stage, revision, and timestamps.
- **Deal activity**: A private chronological creation or stage-movement record containing technical stage identities and actor reference, never copied contact data.

## Success Criteria

- **SC-001**: Concurrent conversion attempts and a lost-response retry produce exactly one deal, one creation activity, one audit record, and one creation event; the lead remains unchanged.
- **SC-002**: Cross-workspace, out-of-scope, disabled-entitlement, read-only, and revoked-actor cases expose zero unauthorized deal, stage, or history data and commit zero unauthorized changes.
- **SC-003**: Concurrent stage changes from one revision yield one accepted movement and one activity entry; traversal of more than two deal and activity pages returns every matching row once.
- **SC-004**: A real browser user can convert, filter, move, and inspect deals in both language directions at 320px and 1280px. Keyboard users can complete conversion, movement, and configuration without drag-only interaction.
- **SC-005**: Two workspaces can use independent pipeline configurations; an occupied-stage archive is rejected until all deals leave, and a subsequently archived stage retains historical references and can be restored.
- **SC-006**: Injected database failures at deal, activity, audit, event, or idempotency persistence leave no partial state. Successful events and audit data contain no title, labels, contact data, or free text.

## Assumptions and Scope

- P9.01 provides lead capture, scoped assignments, CRM entitlement, dual session/Bearer transport, audit, event, and idempotency patterns.
- Deal creation is explicit from a lead. A lead is not automatically a customer, booking, payment, or follow-up.
- A pipeline read may return a deterministic, non-persisted version-zero default. Save it only inside the first pipeline update or lead conversion transaction; unused workspaces require no tenant data migration.
- Custom stage codes are stable lowercase slugs supplied at creation. Open stage labels are editable; terminal codes and meanings remain fixed and system-localized.
- Sales forecasting, deal values, imports, public conversion, drag-and-drop-only controls, automatic customer conversion, and follow-up scheduling are outside this specification. P9.03 adds follow-up assignment.
