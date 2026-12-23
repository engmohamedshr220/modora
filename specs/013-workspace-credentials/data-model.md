# Data Model — Workspace API Credentials

## ApiCredential

Add to `apps/integrations/models.py`. Workspace and credential references in this feature use protective foreign keys. Timestamp columns are UTC instants managed by the use case.

| Field | Storage and meaning |
| --- | --- |
| `id` | UUID primary key, generated independently of the secret. |
| `workspace` | Required FK to Workspaces. Immutable. |
| `label` | Required `CharField(max_length=80)`. Normalized display label, immutable and non-unique. |
| `scope_mask` | Required small positive integer. Read is 1, write is 2, both is 3. Immutable. |
| `secret_digest` | Required 64-character lowercase hexadecimal SHA-256 verifier of the full prefixed token. Unique. Immutable. |
| `created_at` | Required date-time. |
| `expires_at` | Required date-time, exactly 90 days after creation in the application. |
| `revoked_at` | Nullable date-time. Set once by rotation or revocation. |
| `updated_at` | Derived for serialization as `revoked_at or created_at`. |

Add `api_cred_valid_scopes` (mask in 1, 2, 3), `api_cred_valid_expiry` (expiry after creation) and `api_cred_valid_revocation` (null or at/after creation and before expiry). Index `(workspace, created_at, id)` as `api_cred_workspace_order_idx`. Compute effective status in order: revoked if `revoked_at` is set, otherwise expired at `now >= expires_at`, otherwise active. There is no credential deletion, plaintext field or mutable scope.

## CredentialLifecycleEntry

Append-only private security history. Issued and rotated rows also serve as durable retry records.

| Field | Storage and meaning |
| --- | --- |
| `id` | UUID primary key. |
| `workspace` | Required workspace FK. Use this scope for all history and retry queries. |
| `actor_account_id`, `actor_membership_id` | Required UUID snapshots from the verified live session and locked active owner membership. |
| `action` | `CharField(max_length=8)`, one of `issued`, `rotated`, `revoked`. |
| `credential` | Required FK to resulting credential for issue or rotation, target credential for revoke. |
| `previous_credential` | Nullable FK, set only for rotation. References its revoked predecessor. |
| `occurred_at`, `request_id` | Required timestamp and nullable UUID correlation ID. |
| `key_digest`, `fingerprint` | Nullable 64-character hexadecimal digests. Required for issue and rotation. Revoke leaves both null. |

- `cred_action_valid_shape` checks allowed action values and whether the predecessor, key digest and fingerprint must be set or absent. For rotation also require predecessor ID different from the result ID.
- `cred_action_retry_unique` is a partial unique constraint on `(workspace, actor_account_id, action, key_digest)` when the key digest is present.
- `cred_action_one_replacement` is a partial unique constraint on `(previous_credential)` for `action="rotated"`.
- `cred_action_workspace_time_idx` indexes `(workspace, occurred_at, id)`.
- Supply both credential references from the authorized workspace query or the new credential created in that transaction. Verify workspace matches at append. Do not store labels, verifier values, plaintext keys, arbitrary request payloads or response bodies in this table.
- Preserve retry records for at least 24 hours. P2.01 introduces no purge. A replay resolves its result with a workspace-bound query.
- Keep the lifecycle table outside the business delivery `Event` family. Retain the existing event schema.

## Migration

`apps/integrations/migrations/0002_workspace_credentials.py` depends on `integrations.0001_initial`. Use the existing transitive dependency on `workspaces.0001_initial` for the workspace FK. Add both empty tables, constraints and indexes. Preserve all existing data and create no credentials or credentials history at rollout.
