# Feature Specification — Check Module Entitlements and Limits

**Feature** P1.07 · **Branch** `011-module-entitlements` · **Created** 2026-12-23 · **Status** Implemented

## User Scenarios & Testing

### User Story 1 — Use a module enabled for my workspace (Priority P1)

As a workspace owner with permission for a module action, I want the action to proceed only when the module is enabled in my workspace.

**Independent test.** Give one synthetic workspace access to Professional Profile. Evaluate the same action for an eligible actor in that workspace, in another workspace without the grant, and after disabling the grant.

1. An eligible actor with the required action permission and an enabled workspace grant passes the entitlement check.
2. An absent or disabled grant prevents the action. An enabled grant in another workspace has no effect, including when the same account has a membership there.
3. A grant cannot authorize an actor who lacks the required permission or access to that workspace. An unknown module grants no access.

### User Story 2 — Stay within the workspace's service limit (Priority P1)

As a workspace owner who can add services, I want permitted additions to use the workspace's configured allowance so simultaneous actions cannot exceed it.

**Independent test.** Use a synthetic Service Catalog grant with one available service slot. Run two authorized additions for the same workspace at the same time. Verify exactly one commits and another workspace's use of services has no effect.

1. A positive addition within the configured limit passes the capacity check. An addition beyond the limit is denied in full.
2. The limit applies to the workspace's current retained service records, including drafts and inactive records if those states exist. A grant with a zero limit can allow module access while denying every addition.
3. Two additions competing for the final slot result in exactly one committed addition. A failed or rolled-back attempt leaves the slot available. Disabling a grant or lowering its limit takes effect for subsequent decisions, while existing records remain intact.

### User Story 3 — Keep core workspace access available (Priority P1)

As a workspace owner, I want to create my workspace, find it, and use its settings even if it has no optional module grants.

**Independent test.** Upgrade an existing workspace without adding optional grants, sign in, and read and change its settings. Create a second workspace through the existing setup flow and retry the original request after changing its settings.

1. Existing and newly created workspaces can use authorized core settings with zero optional module grants.
2. Setup replay still returns the original confirmation. Private settings retain their existing access, versioning and change record behavior.
3. Moving to this feature preserves existing workspaces, owner memberships, provisioning receipts and settings events.

### Edge Cases

- A known module with a missing or invalid entitlement fails closed. A missing limit for a module that requires one cannot be treated as unlimited.
- Being above a lowered limit prevents additional consumption. A limit decrease does not remove existing service records or turn a successful access check into a capacity check.
- A failure to read entitlement or usage data prevents the guarded action and is distinguishable from a genuine access or capacity denial.
- A denied actor cannot learn a workspace's module state or usage through an entitlement response.

## Requirements

- **FR-001**. Resolve an optional module's entitlement for the authorized workspace from current data. Require the consuming action to establish its own actor and scope authority before consulting entitlements.
- **FR-002**. Permit module access only with a known module and a valid enabled grant for that workspace. Apply the same entitlement decision across future entry points to a module.
- **FR-003**. Evaluate Service Catalog additions against the workspace's configured finite allowance and its currently retained service records. Deny any request that would put usage above the limit.
- **FR-004**. Apply the limit and record the usage-changing operation together. Competing additions and changes to the grant must be ordered so a later operation uses the committed state. Rollback leaves usage unchanged.
- **FR-005**. Keep unavailable module access, exceeded limits, missing actor authority and dependency failures distinct for authorized callers, preserving privacy for out-of-scope requests.
- **FR-006**. Preserve core workspace setup, discovery and settings for existing and new workspaces with no optional grants. Preserve existing records, receipt replay and settings events.
- **FR-007**. Keep commercial plan selection, prices, grant assignment, and customer-facing module workflows outside this feature. Verify grant and limit rules using synthetic data.

### Key Entities

- **Module entitlement** associates an optional capability and its enabled state with one workspace.
- **Service allowance** is the finite maximum number of retained services for a workspace's Service Catalog.
- **Service usage** is the number of retained service records in the same workspace, supplied by the consuming capability.

## Success Criteria

- **SC-001**. The access matrix permits an enabled grant for the selected workspace and denies missing, disabled, unknown and other-workspace grants. A failed actor check reveals no grant information.
- **SC-002**. Capacity checks pass at the exact allowance and deny requests over it. Zero-limit and lowered-limit cases deny additions without removing existing usage. Counts in a second workspace have no effect.
- **SC-003**. Two concurrent single-unit additions to the final slot produce one committed addition and one capacity denial. A rolled-back addition leaves the slot reusable. Grant disablement committed before the next decision prevents consumption.
- **SC-004**. Upgrading existing data leaves optional grants empty and preserves prior records. Workspace creation, owner discovery, settings, and exact setup replay pass their existing checks with zero optional grants.

## Assumptions and Scope

- Professional Profile and Service Catalog are the representative modules. Their future product specifications own the actions and records that use these checks.
- Commercial decisions in the roadmap remain open. This work establishes decision rules and test fixtures, with no default paid plan, commercial allowance, or automatic grant for existing or new workspaces.
- The deliverable is an application-layer contract for optional capabilities. Workspace setup, discovery and settings are core operations. The roadmap assigns plan and grant management to later onboarding and launch work.
