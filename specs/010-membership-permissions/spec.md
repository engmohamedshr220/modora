# Feature Specification — Resolve Workspace Membership and Role Permissions

**Feature** P1.06 · **Branch** `010-membership-permissions` · **Created** 2026-12-23 · **Status** Locally verified

## User Scenarios & Testing

### User Story 1 — Use workspace settings as the owner (Priority P1)

As a signed-in workspace owner with an active membership, I can find my workspace and read or save its settings. I can own a workspace while belonging to other workspaces.

**Independent test.** Create a workspace using the setup flow. Sign in as its owner, open settings and save one supported change. Add a membership for that same account in a different workspace and repeat the flow for the owned workspace.

1. A current, eligible session with an active owner membership for the owned workspace can discover it, read its settings, and save supported settings changes.
2. An account with no owned workspace continues to see the workspace setup flow. A membership elsewhere does not turn that workspace into its owned workspace.
3. A workspace settings edit retains the existing version and change recording rules. An exact retry of workspace setup still returns its original confirmation.

### User Story 2 — Keep workspace settings private (Priority P1)

As a workspace owner, I can rely on Modora to restrict private settings to the current authorized owner, even if someone knows the workspace identifier.

**Independent test.** Use two workspaces and signed-in accounts. Attempt reads and saves with an unrelated account, an active non-owner member, an inactive owner membership, a missing owner membership, and an inconsistent owner role. Compare the results with an unknown workspace.

1. A valid session for another account, an active membership without the settings permission, an unrecognized role, and an inactive or missing owner membership each receive the same unavailable result as a nonexistent workspace. No settings or version are disclosed.
2. The owner role grants settings access only when the account is also the recorded owner of that workspace. A role in one workspace cannot grant permissions in another.
3. A missing, expired, revoked or ineligible session requires authentication. A failed authorization changes no workspace data and records no settings event.

### User Story 3 — Apply membership changes during active use (Priority P1)

As a workspace owner, I need a membership or session change to take effect while an old settings page is still open.

**Independent test.** Open the settings page, then remove the fixture owner's settings authority while leaving the session live. Read the settings again and try to save the old draft. Repeat with a membership change ordered against an in-progress save.

1. The next request begun after a committed membership change checks the new membership. A prior session, page, or successful request cannot supply continuing settings access.
2. If membership access is removed before a save acquires its write authority, the save applies nothing. If a save acquires authority first and commits, that save can succeed once, and subsequent calls obey the new membership.
3. The existing workspace page clears private state on access loss and follows the existing Arabic and English access recovery behavior.

### Edge Cases

- An account may own one workspace and belong to another. Revoking the other membership does not affect access to the owned workspace.
- An owned workspace with missing or inactive owner authority uses the hidden-workspace outcome when discovered. The absence of any owned workspace still leads to setup.
- An unrecognized role, status or requested action grants no authority. An authorization dependency failure produces a temporary failure and prevents the settings edit.

## Requirements

- **FR-001**. Check a current eligible platform session and an active membership for the selected workspace before returning private settings or applying a settings change.
- **FR-002**. Resolve permissions explicitly by membership role. In the pilot, settings read and write require the active owner role and agreement with the workspace's recorded owner. Ownership alone grants no access.
- **FR-003**. Keep unauthorized settings and their versions hidden from signed-in callers. Preserve the distinction between a session that requires authentication, unavailable private settings, and a temporary dependency failure.
- **FR-004**. Use the same permission policy for owned workspace discovery, the settings read, and both authorization checks for a settings save. Continue to offer creation when the account owns no workspace.
- **FR-005**. Recheck write authority at the point of the settings change. Order the write with changes to the relevant membership and with session revocation. Rejected writes preserve settings, version, and event count.
- **FR-006**. Keep the existing bilingual workflow, workspace setup and replay, stale-save protection, and committed settings event behavior.
- **FR-007**. Resolve permissions from current records for each operation. Keep account and workspace scope part of every membership decision.

### Key Entities

- **Workspace ownership** records the single owner account of a workspace.
- **Membership** links one account and one workspace. It supplies a role and status.
- **Role permission** grants a specific action within the membership's workspace. Workspace settings are the first actions using this policy.

## Success Criteria

- **SC-001**. A valid owner can discover the owned workspace, read the saved settings and save a valid change while holding a membership elsewhere. An account with only a non-owner membership sees setup. An exact setup retry returns the original confirmation.
- **SC-002**. Every signed-in case in the denial matrix returns the same unavailable settings outcome as an unknown workspace, exposes no settings or version, and causes zero changes or events. Missing, expired, revoked and ineligible sessions require authentication.
- **SC-003**. In the two ordered membership-change and save cases, a membership change committed first prevents the edit and records zero events. A save committed first records exactly one event, and the next settings request is denied using the new membership.
- **SC-004**. The existing Arabic and English settings flow passes discovery, read, save and access-loss checks. A denied request cannot restore private settings to the page.

## Assumptions and Scope

- The pilot inherits P1.05's owner-only policy for settings. Existing non-owner role values carry zero settings permissions. No new business action is introduced.
- P1.04 supplies workspaces and owner memberships, and P1.05 supplies settings and their change event. Test fixtures supply additional membership states.
- P1.07 owns module entitlements and limits. P1.08 owns audit history. P2 owns developer credential authorization and signed delivery. Team administration and branch or department scope belong to P6.
