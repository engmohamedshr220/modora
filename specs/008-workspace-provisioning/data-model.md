# Data Model — P1.04 Workspace Provisioning

## Workspace and owner membership

| Record | Fields and ownership | Invariants |
| --- | --- | --- |
| `workspaces.Workspace` | UUID `id`, unique `owner` FK to `identity.PlatformAccount`, protected on delete, `name`, `default_locale`, `currency`, `time_zone`, UTC `created_at` and `updated_at` | Unique owner at the database. Name is plain text, 1–120 Unicode code points after NFC and trim. Locale is constrained to `ar` or `en` in this slice. Initial currency and time zone are `EGP` and `Africa/Cairo`. |
| `workspaces.Membership` | UUID `id`, required `workspace` FK and `user` FK to `identity.PlatformAccount`, `role`, `status`, UTC `created_at` and `updated_at` | Unique `(workspace_id, user_id)` plus a conditional unique constraint on `workspace_id` where `role = 'owner'`. Provisioning creates `role='owner'`, `status='active'` for the workspace owner. Keep role/status fields extensible for P1.06. |

Workspace ownership is determined by `Workspace.owner_id`. Active owner membership is created only by the provisioning use case in this slice, using the same validated account for both rows. There is no partial or provisional workspace state. The active member belongs to the workspace as a whole. Branch and department fields are introduced when those scopes exist. An unrelated membership in another workspace stays unchanged, and this model allows such rows for later membership work. The owner's overview filters by `owner_id`, with no membership fallback or caller-supplied workspace ID.

## Provisioning receipt

`workspaces.ProvisioningReceipt` has a one-to-one `account` FK and a one-to-one `workspace` FK, a lowercase SHA-256 `key_digest`, a lowercase SHA-256 `fingerprint`, the original JSON resource `response_body` and UTC `created_at`. Use the same `PlatformAccount.id` as the stored workspace owner and enforce that relationship in the provisioner. This table represents one operation and one winning result per account, so its unique account constraint also enforces uniqueness within the account and provisioning-operation scope. Store only successful 201 responses. Keep the single bounded receipt through this feature, meeting the minimum 24-hour window. P2.03 owns the final shared retention policy. Replay still requires current session authority and ownership of the referenced workspace. A name change in a later feature does not alter the receipt. The overview reads the live workspace.

Compute the key digest from the submitted ASCII key and the fingerprint from the normalized create input as specified in the [browser API](contracts/browser-api.md#request-normalization). Persist neither the raw key nor a credential. A transaction-local advisory lock handles transient in-flight state. A rollback releases it and leaves no pending row. Exact replay and changed-input conflict are resolved against the winning receipt before evaluating the distinct-attempt conflict.

## Workspace creation event

`integrations.Event` has a UUID `id`, a required workspace FK, `type`, positive integer `version`, UTC `occurred_at`, optional UUID `request_id`, `actor_type`, UUID `actor_id` and a JSON `data` object. In this slice the record is append-only through the application recorder and constrained to one `workspace.created` per workspace. The provisioner supplies the new membership ID as the actor and the workspace's `updated_at` as the transition instant. There is no delivery or subscriber row. [Event contract](contracts/workspace-created-event.md)

## Write and migration order

The workspaces initial migration depends on identity's `0003_passwordrecoverychallenge`. The integrations initial migration depends on the workspaces initial migration. This keeps data references acyclic. Create no records for pre-existing accounts. The identity credential lock precedes owner lookup and all workspace changes. In one transaction insert workspace, membership, event and receipt, then respond after commit. Failed writes roll back each of these inserts together. [Transaction and locking](plan.md#transaction-and-locking)
