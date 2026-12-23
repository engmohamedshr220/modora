# Feature Specification: Create One Owned Workspace with Safe Retries

**Feature** P1.04 · **Branch** `008-workspace-provisioning` · **Created** 2026-12-23 · **Status** Planned

## User Scenarios & Testing

### User Story 1 — Create my workspace (Priority P1)

A signed-in person with a verified account can open Workspace from their account, name their workspace and confirm setup in Arabic or English. The saved workspace appears with the person as its active owner.

**Independent test** — Sign in as a verified person who owns no workspace, submit a valid name once and reopen Workspace. The same workspace remains visible.

1. Given an eligible person with no owned workspace, when they confirm a valid name, then one private workspace and its active owner membership are created together.
2. Given a person already belongs to another workspace, when they confirm creation, then they gain ownership of their new workspace and their existing membership remains unchanged.
3. Given an invalid name, when the person attempts to submit, then they see a field error and can correct it without creating any records.

### User Story 2 — Recover from duplicate or interrupted submissions (Priority P2)

A person can resume after a lost confirmation or concurrent submit and reach their saved workspace.

**Independent test** — Send overlapping submissions from two signed-in tabs, then reopen Workspace in a fresh tab. Both tabs can reach the same workspace, with exactly one creation.

1. Given an attempt is still being processed, when the person repeats it, then they can retry after a short wait.
2. Given creation succeeded but the confirmation was lost, when the same attempt is retried, then the original confirmation is returned. Reopening Workspace also shows the saved result.
3. Given the same attempt is reused with changed details after success, when it is submitted, then it is rejected and the saved workspace remains intact.
4. Given two different attempts compete, when one succeeds, then the other can recover by opening the workspace that won. If creation fails partway, a subsequent attempt can succeed without inheriting partial records.

### User Story 3 — Keep workspace setup private (Priority P3)

A person can see only the workspace they own, and someone without an eligible session must sign in before accessing setup or workspace details.

**Independent test** — Create workspaces as two verified accounts, then switch sessions and attempt to open or retry the other account's setup. Each account sees only its own data.

1. Given a missing, expired or revoked session, when a visitor opens or submits workspace setup, then sign-in is required and no workspace information is disclosed.
2. Given two accounts reuse the same attempt identifier, when each submits its own setup, then each result is scoped to that account.
3. Given a person has access to another workspace as a member, when they open their owned-workspace overview, then the overview shows only their own workspace or the setup form.
4. Given the interface switches languages or narrows to a mobile viewport, when a person completes setup or handles a retry, then the action, error and success states remain accessible in the selected language and reading direction.

### Edge Cases

- Double submit, two tabs with different names, lost confirmation, reload and reauthentication.
- Blank, overlong and invalid names, including pasted Arabic and mixed-direction text.
- A session expires or is revoked while a request is pending. A request denied after revalidation makes no changes.
- A temporary failure or request limit shows a retry state. A failed creation leaves no workspace, owner membership, recorded creation event or completion receipt.

## Requirements

### Functional Requirements

- **FR-001** Workspace setup and the owned-workspace overview require a current session for a verified, active account. The system determines the owner from that session.
- **FR-002** Any eligible account may explicitly create at most one workspace it owns, regardless of memberships elsewhere. The workspace and its active owner membership are created together. Memberships elsewhere are preserved.
- **FR-003** A person supplies one workspace display name of 1–120 characters after trimming. Names may be Arabic, English or mixed and may match another workspace's name. Setup uses the selected language at submission as the initial workspace language.
- **FR-004** The system confirms a successful attempt only after it has saved the workspace, owner membership, creation event and retry receipt together. Partial failures leave all four absent.
- **FR-005** Retrying the same completed attempt with the same details returns its original confirmation for at least 24 hours. Reusing a completed attempt with changed details is rejected. An in-progress retry may be repeated after a short wait.
- **FR-006** A different attempt after ownership is established cannot replace or rename the workspace. The person can open their saved workspace. Reopening the overview independently of an attempt shows the current owned workspace, if any.
- **FR-007** Ownership lookups and retry receipts are private to the signed-in account. The system rejects unauthorized requests without disclosing ownership or membership details.
- **FR-008** The setup, overview and feedback are available in Arabic and English, use the selected reading direction and support keyboard operation on mobile and desktop. The in-page retry preserves the attempted details when the confirmation is uncertain.
- **FR-009** The system bounds repeated create attempts and gives the person a clear retry state when service is temporarily unavailable. A request that was declined to protect the service creates no records.

### Key Entities

- **Workspace** — Private business space with one owner, a display name and initial regional settings.
- **Owner membership** — Active membership connecting the new workspace to its owner, independent of membership in any other workspace.
- **Provisioning receipt** — Private record of the account's completed attempt and original confirmation.
- **Workspace creation event** — Single record of the successful creation, scoped to the created workspace.

## Success Criteria

### Measurable Outcomes

- **SC-001** An eligible account creates its workspace from the account area with one required text field and one confirmation in both Arabic and English, including at 320 and 1280 CSS pixels.
- **SC-002** Each of the paired-submit, lost-confirmation and partial-failure acceptance scenarios ends with exactly one workspace, one active owner membership and one creation event once a valid attempt succeeds.
- **SC-003** All tested missing, expired, revoked and cross-account cases disclose zero private records from another account and produce zero unauthorized workspace writes.
- **SC-004** In both languages, a lost confirmation is recoverable by retrying the pending attempt or by reopening the account's Workspace view. An existing owner sees the saved name and workspace identifier from the original creation.
- **SC-005** In the request-limit and temporary-unavailability scenarios, declined attempts produce zero workspace writes and the user can recover when service becomes available.

## Assumptions

- The local P1.01–P1.03 identity flows supply verified accounts and sessions. Hosted P0.04 acceptance and the authorized staging rehearsal remain delivery gates.
- The pilot starts with EGP and Africa/Cairo. Management of language, currency and time zone is P1.05. Ownership transfer, invitation, general permission resolution, entitlements and audit history are later work.
- Setup creates the application records required for ownership. Templates, branch setup, paid modules, sample data and public publishing are outside this feature.
- The workspace creation event is recorded for the new workspace. Credential-based operations and signed delivery follow P2.
