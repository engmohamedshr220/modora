# Feature Specification: Manage Workspace Locale, Currency and Time Zone

**Feature** P1.05 · **Branch** `009-workspace-settings` · **Created** 2026-12-23 · **Status** Planned

## User Scenarios & Testing

### User Story 1 - Review the workspace defaults (Priority: P1)

As a workspace owner, I can open Workspace from my account and see the current default language, currency and time zone in Arabic or English.

**Independent test**: Sign in as a workspace owner, open Workspace and check all three stored values in both interface languages.

1. **Given** an active owner with a workspace created in P1.04, **when** they open Workspace, **then** they see its saved language and the initial currency and time zone.
2. **Given** the interface is in Arabic or English, **when** the owner changes the interface language, **then** the page uses the corresponding layout direction and labels while showing the same saved defaults.
3. **Given** an account with no owned workspace, **when** it opens Workspace, **then** it sees the existing creation flow. Membership in another workspace confers no access to its settings.

### User Story 2 - Save the workspace defaults (Priority: P1)

As a workspace owner, I can change any combination of the three defaults and confirm which values were saved.

**Independent test**: Save a language-only change and then a currency and time-zone change together. Reload and verify all three values from a new visit.

1. **Given** the settings are current, **when** the owner saves supported values, **then** the changed values are stored together and displayed upon confirmation and reload.
2. **Given** a save contains one supported and one unsupported value, **when** the owner submits it, **then** the entire save is rejected and the owner receives a localized indication of what needs correction.
3. **Given** the saved values already match the submitted values, **when** the owner saves, **then** the business record remains unchanged and no second change is recorded.
4. **Given** an account attempts to open or update settings without a current eligible session and active ownership, **when** the operation runs, **then** it discloses no private settings and makes no change.

### User Story 3 - Recover from a concurrent or interrupted save (Priority: P2)

As a workspace owner, I can recover from a concurrent edit or interrupted save without overwriting a newer change by accident.

**Independent test**: Load the same settings in two tabs. Save different values in each, then verify only the first save was applied before the second tab reviewed the latest values.

1. **Given** two tabs opened the same saved settings, **when** one tab saves and the other submits from its older view, **then** the second save applies nothing and the owner can review the latest values before choosing to save again.
2. **Given** a save may have succeeded before its response was lost, **when** the owner checks the latest values, **then** the page confirms the save if all requested values are present or asks them to review the latest state before resubmitting.
3. **Given** a session ends or changes accounts while the page is open, **when** the page regains focus or receives a delayed response, **then** it hides the previous account's settings and drafts and requires current authorization.

### Edge Cases

- The interface language can differ from the workspace's saved default. Changing either one leaves the other intact.
- A change can fail before it is fully saved. The prior values remain visible on a fresh read and there is no corresponding change record.
- A temporary write cooldown leaves the form available for review and communicates when a retry is allowed.
- Reusing a previous setup confirmation after editing settings returns the original setup confirmation. A new visit shows the current settings.

## Requirements

### Functional Requirements

- **FR-001**: Show the current saved workspace language, currency and time zone in the existing signed-in Workspace view. Support Arabic RTL and English LTR, keyboard interaction and localized save, validation and recovery feedback.
- **FR-002**: Require both current account eligibility and an active owner membership for the requested workspace on every settings read and save. Missing, inaccessible and unrelated workspaces must be indistinguishable to a signed-in caller outside the permitted scope.
- **FR-003**: Let the owner change any nonempty subset of the three defaults. Validate all submitted values before applying any of them and preserve omitted values.
- **FR-004**: Keep workspace language independent of the interface language. Currency and time zone are defaults for future workflows. Saving settings preserves existing financial amounts and currencies, scheduled instants, and location-specific time zones.
- **FR-005**: Save the new values and one workspace-scoped change record together. A no-op, stale, unauthorized, invalid or failed save creates no change record. The record identifies the changed workspace, its new settings, the actor through their owner membership and the time of the change.
- **FR-006**: Detect saves based on older values, preserve the latest saved settings and give the owner a way to compare their draft with the latest values and explicitly resubmit. When a save outcome is uncertain, re-read the current values before allowing another submission.
- **FR-007**: Preserve the existing setup flow, its initial defaults, and the original confirmation for an exact setup retry. Opening Workspace after an edit shows the latest settings.
- **FR-008**: Hide settings until access has been checked. On access loss or account change, discard the previous account's settings and draft. Keep draft information for a recoverable save error only while the same workspace and account are authorized.

### Key Entities

- **Workspace defaults** are the business's saved language, currency and time zone within its workspace.
- **Owner membership** is the active relationship that grants the signed-in owner access to manage those defaults.
- **Workspace change record** captures one committed edit for subsequent integration delivery.

## Success Criteria

### Measurable Outcomes

- **SC-001**: In each supported interface language, an owner can reach the three settings from Account and save a change in one form submission. After reload, all three visible defaults match the saved values.
- **SC-002**: The acceptance cases for signed-out, expired, missing and inactive owner membership, member-only and different-workspace access result in zero settings disclosures and zero changes.
- **SC-003**: Each accepted edit that changes values records exactly one change. Each tested no-op, invalid mixed edit, rolled-back edit and stale edit records zero changes. A lost confirmation does not create a duplicate.
- **SC-004**: Across two simultaneous edits from the same saved version, at most one changes the workspace before review. The other tab can see the winning values and submit a reviewed edit.
- **SC-005**: A workspace created under P1.04 remains editable with its original defaults intact until an owner changes them. An exact creation retry still returns its original confirmation. The bilingual settings workflow passes at 320 and 1280 CSS pixels in both directions.

## Assumptions and Scope

- P1.04 provisions the workspace and its owner membership. P1.05 edits those existing workspace defaults after creation. Initial currency is EGP and initial time zone is Cairo.
- The proposed pilot choices are Arabic or English, EGP/SAR/AED/USD, and Cairo/Riyadh/Dubai/UTC. The choice sets are independent. Currency selection conveys no payment gateway availability or conversion.
- General membership permissions arrive in P1.06, entitlements in P1.07, and audit history in P1.08. Developer credentials and signed delivery are part of P2, including the end-to-end settings scenario in P2.08.
