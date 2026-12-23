# Data Model — P1.02 Account Sessions

## Existing platform identity

`PlatformAccount` is the verified identity from P1.01. `canonical_email` is unique and `credential` points to the Django auth user. The linked credential must be active and usable at sign-in. Pending challenges and standalone Django users confer no platform authority. Keep registration records, auth rows and existing Django sessions intact. [P1.01 model](../005-account-registration/data-model.md)

## PlatformSession

Add the model at `apps/identity/models.py` and the additive migration at `apps/identity/migrations/0002_platformsession.py`.

| Field | Storage | Rule |
| --- | --- | --- |
| `id` | UUID primary key | Internal row identity. Never included in browser responses. |
| `account` | Indexed foreign key to `PlatformAccount` | One account per session. Use cascade on account deletion. |
| `token_digest` | Unique 64-character hex string | SHA-256 of a fresh 43-character URL-safe token from `secrets.token_urlsafe(32)`. The raw value travels only in the session cookie and transient server memory. |
| `issued_at` | Aware UTC datetime | Fixed at successful issuance. |
| `last_activity_at` | Aware UTC datetime | Starts at issue time. Advances only on accepted explicit activity. |
| `idle_expires_at` | Indexed aware UTC datetime | The earlier of last activity plus 15 minutes and absolute expiry. |
| `absolute_expires_at` | Aware UTC datetime | Fixed at issue time plus 8 hours. |

Use a database check for `issued_at <= last_activity_at < idle_expires_at <= absolute_expires_at` and derive deadlines in pure domain functions. The account FK index serves account-wide deletion and the digest index serves authorization. The idle index serves cleanup because idle expiry is always at or before the absolute expiry.

## State and transactions

| Condition | Transition and authority |
| --- | --- |
| Eligible sign-in | Insert a row with a new identifier and `last_activity_at = issued_at`. Send the cookie after commit. A currently live incoming cookie results in a conflict. Stale or unknown cookies do not select the new identifier. |
| Resolve current session | Take one read-only join from the digest to its account and credential. Require a verified active account with a usable credential and server time strictly before both deadlines. Return only an application result. No activity write. |
| Continue current session | Resolve the candidate digest to its account, acquire the linked credential row lock, then re-read and revalidate the session. Sample the server clock after obtaining the lock. Advance activity and idle expiry monotonically without moving absolute expiry. |
| Current sign-out | Acquire the same credential lock for a matching candidate, scoped to its account, before deleting the matching digest row. A missing row is an idempotent success. |
| All-session sign-out | Acquire the current session's linked credential lock and revalidate authority. Delete all rows for that account in the same transaction. A later, new credential sign-in may start a new session. |
| Credential reset or account suspension | Future use cases use the same credential lock and call the identity application revocation operation in the same transaction as the credential change. This plan adds the internal operation, with no public administrative endpoint. |
| Expired row | Access stops at the deadline. In each cleanup run delete at most 500 rows in idle-deadline order, ordered by deadline and ID. Reapply the expiry predicate to the bounded IDs at deletion. Return a count only. |

Sign-in reads the stored password hash and checks it outside the lock. After taking the linked credential row lock, the application rechecks the verified account association, the credential's active state and the checked stored hash before inserting. Use one lock order for issuance, activity and revocation, starting with the linked Django credential row before writing sessions. Cleanup deletes only expired rows and does not acquire credential locks. Passive reads that start after revocation commits must reject the old token.

## Sign-in admission

Use a dedicated Redis prefix `modora:identity:signin:v1` with hashed source and canonical-address key components. The atomic fixed-window admission uses budgets of 20 per source and 8 per canonical address in 900 seconds, and 60 globally in 60 seconds. Reuse the registration adapter's atomic increment and TTL logic. These are initial application defaults for verification. They remain separate from registration quotas.

## Migration checks

Apply `0002_platformsession` on empty PostgreSQL and on the P1.01 graph with synthetic platform accounts, pending challenges, operational users and Django sessions. Verify existing values and usable registered credentials after upgrade. Verify no migration drift and no work on a second migration run. Preserve the additive table for any application rollback that occurs after use.
