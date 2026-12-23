# Data Model for Membership and Role Permissions

## Existing records

| Record | Fields used | Rule |
| --- | --- | --- |
| Workspace | `id`, `owner_id` | The requested scope matches `id`. The account can own at most one workspace. Pilot settings require `owner_id` to match the verified account. |
| Membership | `id`, `workspace_id`, `user_id`, `role`, `status` | The exact workspace and account pair has at most one row. Only `status=active` qualifies. The existing uniqueness constraint for `role=owner` continues to apply. |
| Platform account and session | Identity's account ID and session eligibility | Identity owns session checks. Permissions are evaluated for the account it resolves. |
| Settings event and provisioning receipt | Existing event envelope and receipt snapshot | A changed settings save uses the locked membership ID for its event actor. Exact provisioning replay remains bound to the creating account and receipt fingerprint and returns the original snapshot. |

All records use the existing schema and constraints. P1.06 requires zero migrations and zero backfills. Membership role and status values remain stored as they are.

## Role grants

| Role | Required status and relationship | Grants |
| --- | --- | --- |
| `owner` | `active`, membership scoped to both IDs, workspace owner equals membership account | `workspace_settings:read`, `workspace_settings:write` |
| Any other role value, including `member`, `staff` and unknown values | Any | Empty |
| Any role with an inactive or unknown status, or an inconsistent owner relationship | Any | Empty |

Each permission is an exact, case-sensitive string. Unrecognized action strings grant nothing. Grants are computed per operation from the database membership and the domain role table. An account's membership elsewhere plays no part in the decision. The feature makes no membership state transitions. Use synthetic fixtures for changes exercised by the acceptance tests.
