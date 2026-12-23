# Design Decisions for P1.06

## Pilot role policy

Use an explicit workspace-role permission table in the Workspaces domain. The active owner role grants `workspace_settings:read` and `workspace_settings:write` when the membership's account is also the workspace owner. All other role values, membership statuses and unknown actions grant zero settings permissions. This encodes the existing P1.05 access rules and allows an implementing agent to verify the entire matrix. Configurable role definitions and assignment flows belong to the team roadmap. See [domain ownership](../../docs/domain-model.md) and [P1.05 requirements](../009-workspace-settings/spec.md).

## Shared scope and fresh authority

Use one Workspaces application query for membership matches. The query takes the verified account ID, workspace ID and action and uses the pure role table. Settings reads can load the workspace through the authorized membership in the same statement. Owned discovery can check the same predicate through a correlated existence check. The write uses the same predicate twice, once before Redis admission and again when locking the membership inside its transaction. This preserves bounded queries and checks current records after changes. A permission cache would need a separate invalidation contract with later membership-writing features.

## Ordered writes

Retain the P1.05 database transaction and lock sequence. Identity locks and validates the active account and session, then Workspaces locks the owned workspace and the scoped membership. Use a membership-row-only lock for the last query and preserve the configured lock timeout. The actor recorded in the settings event comes from that locked membership. Testing both commit orders with PostgreSQL verifies access decisions against committed state. See the [existing application sequence](../009-workspace-settings/plan.md#read-and-write-ordering).

## Transport and release scope

Use the existing browser routes and response rules for this capability. The settings resource remains hidden from callers without its read permission, so missing write authority is also hidden under this pilot policy, where both settings grants belong to the same role. The membership check is a read of authorization data. Settings changes continue to record the P1.05 event. P1.07, P1.08, P2 and P6 supply the subsequent entitlement, audit, credential, delivery and team capabilities. See the [roadmap](../../docs/roadmap.md#delivery-phases).
