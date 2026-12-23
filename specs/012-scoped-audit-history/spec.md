# Feature Specification — Scoped Audit History

**Feature** P1.08 · **Branch** `012-scoped-audit-history` · **Created** 2026-12-23 · **Status** Planned

## User Scenarios & Testing

### User Story 1 — Attribute workspace creation (P1)

As a workspace owner, I want successful setup to leave a record of when and under which membership the workspace was created, so a later review can trace its origin.

**Independent test.** Create a workspace and repeat the same request. Verify exactly one creation entry for that workspace, attributed to its new owner membership.

1. **Given** an eligible account without a workspace, **when** setup succeeds, **then** the workspace and its creation entry become durable together.
2. **Given** a successful setup, **when** a client repeats the original request or retries after losing the response, **then** it gets the original result and the history still contains one creation entry.
3. **Given** a failed setup or a competing request that fails to create the workspace, **when** the attempt ends, **then** it leaves no additional entry.

### User Story 2 — Attribute committed settings changes (P1)

As a workspace owner, I want the workspace history to identify who changed its defaults, when, and which defaults changed.

**Independent test.** Update two settings and submit a third with its current value. Verify one entry that names exactly the two changed settings.

1. **Given** an authorized owner with current settings, **when** they save a changed language, currency or time zone, **then** one entry records the change with their workspace membership and the time of the saved update.
2. **Given** a settings read or a no-op, invalid, denied, rate-limited or stale submission, **when** it completes, **then** the history count stays the same.
3. **Given** an audit entry cannot be saved, **when** the operation fails, **then** the workspace change and all related records are rolled back. A fresh authorized retry can succeed.
4. **Given** simultaneous settings submissions based on the same version, **when** one commits and the other becomes stale, **then** only the winner appears in history.

### User Story 3 — Keep history private and scoped (P1)

As a workspace owner, I want audit entries isolated to my workspace and limited to information needed for accountability.

**Independent test.** Change settings in two workspaces, then attempt a cross-workspace change. Verify each successful entry uses its own workspace and membership and each denied attempt leaves both histories unchanged.

1. **Given** a user with no settings authority in the requested workspace, **when** they attempt a change, **then** the response and history reveal no information about that workspace.
2. **Given** existing workspaces when audit capture begins, **when** their owners next save changes, **then** those changes are recorded and earlier operations remain outside the capture period.

### Edge Cases

- An update returning a setting to a previous value is a new change if it differs from the current value.
- A later revocation or role change preserves the recorded actor membership identifier.
- Separate operations can share a request correlation identifier. Each entry still has its own identity.
- A workspace created before capture began can have settings history starting with its first post-rollout change.

## Requirements

### Functional Requirements

- **FR-001** Record one entry for each committed workspace creation and each committed settings change. A multi-field settings update creates one entry.
- **FR-002** Store the entry's own identifier, workspace, action, acting membership, operation timestamp, and request correlation identifier when available. The acting membership must belong to the entry's workspace.
- **FR-003** For a settings update record the names of the changed allowed defaults. Creation has an empty field list. Omit setting values, workspace names, account identifiers, contact data, credentials, network identifiers, request bodies and headers.
- **FR-004** Commit the audit entry with the mutation and related records. An audit storage failure fails the whole mutation. A rollback, rejected attempt, no-op, read or replay appends nothing.
- **FR-005** Apply existing workspace authority. Scope appends to the new workspace and its owner membership during setup, or to the authorized workspace and acting owner membership for updates. Audit capture is part of the workspace core.
- **FR-006** Preserve existing operation responses and event contracts. Start capture with new commits and preserve existing workspace data and events.
- **FR-007** Make capture append-only through application workflows. Retain entries across ordinary workspace and membership changes. Keep audit history internal in this feature. History browsing, export, denied-attempt logging, other action types and automatic expiry are outside P1.08.

### Key Entities

- **Workspace audit entry** — Private record of a committed workspace action and its attribution.
- **Workspace membership** — Identifies the acting member in the workspace at the time of the action.

## Success Criteria

- **SC-001** One successful setup and any number of exact retries yield one creation entry. In a concurrent creation test, only the committed winner produces an entry.
- **SC-002** Each saved settings change produces one entry with the exact changed field names. Reads, no-ops and rejected changes produce zero entries. Two concurrent submissions from the same version produce one settings entry.
- **SC-003** In both flows, a forced audit write failure leaves zero records from the failed attempt and preserves the prior workspace state. An authorized retry appends exactly one entry.
- **SC-004** In a two-workspace test, every entry matches its own workspace and acting membership. Cross-workspace attempts append zero entries. Every stored audit entry matches the approved field list.
- **SC-005** Existing workspaces, memberships, entitlements, receipts and integration events survive rollout. Rollout creates zero historical audit entries, and existing setup and settings clients continue to work.

## Dependencies and Assumptions

- P1.04 workspace creation, P1.05 settings, and P1.06 membership permissions supply the existing write paths and authority. Optional P1.07 grants have no bearing on these core operations.
- Initial actions are workspace-wide. Branch and department audit scope will be defined with actions at those levels.
- P1.08 retains entries without an automatic expiry rule. The production retention duration and any controlled purge workflow remain product decisions.
