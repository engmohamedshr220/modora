# Workspace Entitlement Application Contract

## Inputs and scope

The Workspaces application exposes `require_module_access(workspace_id, module_code)` and `require_module_capacity(workspace_id, module_code, *, requested_units, count_usage)` in `apps/workspaces/application/entitlements.py`. Each returns `None` on success and raises a typed failure otherwise. Neither returns entitlement rows, allowance values, usage counts, or remaining units.

A consuming use case establishes current actor authority and the exact target workspace before either call. It passes a UUID from that authorized scope and a known module constant chosen in server code. A client cannot choose the module key or submit the storage limit or current usage. The entitlement helpers check workspace eligibility for the module. Actor permission, branch or department scope, and business validation stay with the consuming use case.

## Module access

`require_module_access` uses at most one indexed query scoped by workspace and module. It checks the latest committed enabled state and configured limit shape. An unknown code requires no query and raises `EntitlementRequired`. A missing, disabled, or malformed grant raises the same error. Passing this check establishes only the module-access decision. Limited resource additions call the capacity method inside their write transaction.

## Limited additions

Call `require_module_capacity` inside the same PostgreSQL transaction that persists the added units. The outer transaction must be active when the helper is called. The helper checks `connection.in_atomic_block` and raises `TransactionManagementError` if called outside it. An unknown module raises `EntitlementRequired` and a known module with no capacity policy raises `ValueError`. Require `type(requested_units) is int` and `requested_units > 0` before any grant lookup.

1. Where the consuming use case already locks session, workspace or membership rows, acquire those locks in their established order. Acquire the entitlement lock after them and before any new resource mutation or usage read.
2. Lock one grant using `WorkspaceEntitlement.objects.select_for_update()` scoped by both IDs. Select by the grant's identity without filtering on the enabled flag. After lock acquisition, validate its current enabled state and limit. A missing or denied grant bypasses the usage callback.
3. Invoke `count_usage(workspace_id) -> int` once after the lock. The callback must count retained rows in that workspace on the same connection inside the caller's transaction. For Service Catalog, use a workspace-filtered database aggregation. Reject a negative, boolean, or non-integer result as `ValueError`.
4. Evaluate `current_usage + requested_units <= unit_limit`. Raise `PlanLimitReached` if the entire addition would exceed the limit. The consumer persists the approved mutation in the same transaction before releasing the lock. All operations that increase the same count use this lock and read order. A trusted writer changing enablement or limit locks and updates that same grant row. Commit or rollback in the consuming use case releases the lock.

The check does not reserve capacity outside the transaction. Idempotency and any transactional event belong to the consuming mutation. Exact replay of a committed mutation uses its existing receipt and adds zero new units. Redis, cached usage and external calls play no part in this calculation.

## Failure handling

| Outcome | Application contract | Eventual consumer response |
| --- | --- | --- |
| Missing, disabled, unknown or invalid module grant | `EntitlementRequired` | `403 entitlement_required` for an authorized actor |
| A valid addition exceeds a configured limit | `PlanLimitReached` | `403 plan_limit_reached` |
| Unauthenticated or lacks actor authority | Caller stops before entitlement lookup | Existing `401`, hidden `404`, or visible-resource `403` rules |
| Operational or interface failure reading grant or usage | Existing Workspaces `Unavailable`, preserving a retry hint when PostgreSQL reports a lock timeout | Existing `503 service_unavailable` mapping |
| Invalid trusted arguments or missing transaction | `ValueError` or `TransactionManagementError` as defined above | Internal programming failure. Handle user input validation in the consuming use case. |

Consumers translate operational errors after rolling back the outer transaction. Unexpected exceptions propagate through the consumer's existing sanitized failure path. The two new typed denials carry no tenant data. This feature adds no route or event. P1.04 provisioning and P1.05 core settings retain their existing response and event contracts. [Repository operation conventions](../../../docs/contract-conventions.md#part-a--operations)
