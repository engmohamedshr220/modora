# Application Contract — Workspace API Credentials

## Management authority and ordering

Add `api_credentials:manage` to Workspaces' owner permission vocabulary. Expose `credential_owner_membership(account_id, workspace_id, *, lock=False)` from `apps/workspaces/application/permissions.py`. It returns the granting membership UUID or `None`. Locked mode requires an active transaction and locks the owned Workspace first, then the same active granting Membership row. This keeps settings and management lock ordering compatible.

Integrations management methods take the browser session token, explicit workspace UUID, trusted source and, for writes, the operation inputs and request ID. First resolve the session through Identity, then resolve Workspaces authority before reading credential data. Apply admission after that check and before opening a transaction. Validate semantic inputs with Integrations domain rules. For each mutation use a durable transaction with this lock order:

1. Identity's `locked_account_id` revalidates the current session and matches the original account.
2. Workspaces locks the workspace and owner membership in the order above and revalidates its grant. The workspace row serializes same-workspace credential writes and retries.
3. Resolve the retry record by authorized workspace, account, action and key digest before checking rotation status. Resolve any target and result by both workspace ID and credential ID. An exact retry returns current metadata, even if the result is now revoked or expired.
4. For a fresh operation, obtain the operation time after locks. Modify credential state and append its lifecycle entry within the transaction. Return a secret-bearing result only after the durable transaction exits successfully.

Expose `list_credentials`, `issue_credential`, `rotate_credential` and `revoke_credential` in `apps/integrations/application/credentials.py`. Map database/driver operational and interface failures to a transport-neutral unavailable outcome, including existing statement timeouts. Roll back on unexpected persistence errors and sanitize responses. Do not make network calls under locks.

## Lifecycle and replay

- **Issue.** Write one credential with a new verifier, expiry set to `now + 90 days`, and one `issued` entry. Hash the exact idempotency key, and hash method, route and canonical normalized JSON for the fingerprint. Canonicalize label and sort scopes before hashing.
- **Rotate.** For a fresh key, require active status. Set the old `revoked_at = now`, mint a new credential with the same label and scope mask and a new full lifetime, and append one `rotated` entry linking both. A fresh key on an inactive target fails. Same-key retry after a prior successful rotation returns the original successor's current metadata and never creates another.
- **Revoke.** For an active record, set its `revoked_at` and append one `revoked` entry. For any inactive record, return its current metadata without writing. A rotated predecessor remains the target of its own revoke action.
- A known target in another workspace and a missing target return the same result, with neither credential state nor history changed. No credential action emits an Integrations delivery event.

## Bearer resolution

In `apps/integrations/application/credential_auth.py`, expose `authenticate_credential(token, *, source)` returning an immutable principal with `credential_id`, `workspace_id` and exact allowed scopes. Apply the source budget before any credential lookup for attempted bearer authentication, including malformed attempts. The adapter accepts only the fixed token shape and computes one SHA-256 verifier. Query the unique verifier on the primary database. Test current expiry and revocation with one clock reading. Apply the authenticated workspace and credential budgets after verification and before returning the principal. Self-inspection derives its metadata from that same verified row using an application use case and performs no second lookup. Return a typed authentication failure for missing, malformed, unknown and inactive credentials.

`require_scope(principal, scope)` requires exact granted membership in the supported scope set and otherwise raises a permission-denied outcome. Self-inspection needs only a valid credential. Later business callers must re-resolve authority for each request, use the principal workspace on all reads/writes, apply feature entitlements when applicable, and define transaction-time authority checks for their mutations in P2.08. A request that begins after revocation commits cannot authenticate with the old secret. There is no positive authentication cache.

## Shared admission

Use the trusted source resolver already used by browser workspace APIs and the existing atomic `modora/redis_admission.py` script. Maintain independent Redis budgets under `modora:integrations:credentials:v1`. Store HMAC-derived identifiers for rate keys and use only source or verified IDs as inputs. Treat Redis failure as unavailable and perform no mutation or authentication success. All default counts below use a 60-second window and can be tuned through Django settings.

| Budget group | Scope and count |
| --- | --- |
| Management list | 60 per account/workspace and 120 per source |
| Issue and rotation | 10 per account/workspace and 30 per source, shared by both actions |
| Revoke | 30 per account/workspace and 60 per source, independent of issue and rotation |
| Bearer input | 120 per source, checked before lookup |
| Verified bearer | 60 per credential and 300 per workspace, checked after lookup |

The application receives secret and admission functions through Integrations wiring. The domain contains scope, label and state rules and has no framework dependencies.
