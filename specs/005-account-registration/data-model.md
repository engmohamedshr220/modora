# Data Model — P1.01 Account Registration

## PlatformAccount

| Field | Rule |
| --- | --- |
| `id` | Opaque UUID primary key for future platform references. |
| `credential_id` | Required one-to-one relation to `settings.AUTH_USER_MODEL`. Protect the relation from accidental credential deletion. |
| `email` | Validated delivery address, with the recipient's local-part spelling. |
| `canonical_email` | Non-null, database-unique comparison value, maximum 254 bytes after normalization. |
| `verified_at`, `created_at`, `updated_at` | Server timestamps in UTC. The initial values are set together. |

Every platform account is verified at creation. Pending requests live in `EmailVerificationChallenge`. New auth rows hold the password hash and an opaque unique username, with ordinary privileges. Platform login email is read from this model by future identity features. Existing auth rows, sessions and hashes remain as they were. Do not backfill platform accounts from baseline auth users.

## EmailVerificationChallenge

| Field | Rule |
| --- | --- |
| `canonical_email` | Unique comparison value. This is the serialization key for issue, resend and completion. |
| `email`, `locale` | SMTP recipient and `en` or `ar` for this generation. |
| `generation` | Unique UUID, replaced for every accepted send request. Identifies Celery work and fences stale completions. |
| `encrypted_code` | Authenticated ciphertext with generation and canonical address in its payload. Cleared on consumption, suppression or expiry. Never rendered from a model or sent to a broker. |
| `issued_at`, `expires_at`, `consumed_at` | Server UTC times. Expires 15 minutes after issue. Consumption is stored only after a successful account write. |
| `delivery_state` | `pending`, `leased`, `sent`, `failed`, or `suppressed`. Independent of whether a code is current. |
| `attempt_count`, `next_attempt_at` | Bounded per generation. Indexed due work ordered oldest first. |
| `lease_id`, `lease_until` | Required while leased, otherwise empty. A fresh lease has a new identifier. |

### State changes

- **Issue or resend.** After Redis admission, insert or replace the challenge in a short transaction. Use the unique address constraint to handle concurrent first inserts and lock the current row before changing it. Use the same write path for new, pending and registered addresses. Existing accounts are checked separately by delivery and completion. Commit the generation and pending mail together. A failed commit preserves the old generation. A best-effort wake-up runs after commit. A broker error leaves the durable work available to the periodic dispatcher and does not change the acknowledgement.
- **Deliver.** Claim eligible work for the current generation using a short transaction. Suppress pending work for an already registered address. Use a 30-second lease with a bounded SMTP timeout of 5 seconds, then conditional generation-and-lease update. Do external delivery outside the transaction. Cap send attempts at three and retry transient failures after 15 and 45 seconds where expiry permits. Terminal delivery failure keeps the generation valid until expiry in case an earlier attempt reached the recipient. A stale task can neither alter a replacement nor resurrect a consumed code.
- **Complete.** Admit using Redis, verify the current code and evaluate password rules before hashing. Prepare the password hash outside the lock. Re-read the locked row and recheck generation, expiry, unconsumed state, proof and absence of a platform account before committing the auth credential, platform account and code consumption. Database uniqueness is the final duplicate guard. Roll back all three writes on failure. Invalid or racing submissions receive one generic failure when their code is no longer valid.
- **Expire and clean up.** Treat `now >= expires_at` as expired on every use. A scheduled sweep deletes expired or consumed challenge rows in batches of at most 100 after one hour from expiry or consumption, respectively. Clear expired ciphertext promptly in bounded sweeps. The cleanup query must recheck the selected generation to preserve a concurrent replacement. Use counts and duration for operations evidence.

Keep one dispatcher scheduled per environment. Wake-ups and sweeps may overlap safely. Each sweep publishes at most 100 eligible generation IDs per minute, with short-lived sweep messages. Delivery tasks independently claim and fence work. Record safe outcomes and queue age. No full-table scans, arbitrary payloads, or SMTP calls in transactions.

## Redis admission

One namespaced, atomic shared decision for each valid mutation. Use expiration-backed windows anchored to the first accepted request for each key. Set all cooldown and quota keys on accepted admission, regardless of account state. Denials do not extend windows. For multiple exceeded limits, return seconds until all applicable windows permit an action. Budgets are provisional pilot defaults and configurable through identity settings.

| Action | Per source | Per canonical email | Other constraints |
| --- | --- | --- | --- |
| Request | 12/hour | 3/hour | Combined send limits below |
| Resend | 12/hour | 3/hour | Combined send limits below |
| Request and resend combined | 20/hour | 5/hour and one send per 60 seconds | 60/minute globally |
| Complete | 40/15 minutes | 10/15 minutes across generations | 60/minute globally |

Keys use a stable namespace and keyed identifiers. Source is the real direct peer locally or provided by the single trusted staging hop, and is never read from caller-provided forwarding chains. Limits are independent of account existence and remain shared across all app processes. Redis failure denies the action with a service-unavailable response. Protect the email sender and password hasher with the above separate global budgets.

## Migration and recovery

Use one additive identity migration with a swappable auth dependency and no auth data rewrite. Verify it on empty PostgreSQL and on the applied P0 graph with a synthetic auth user and session. Preserve the baseline user, stored hash, privileges and session row after upgrade. Verify the repeated migration is a no-op. If an approved rollout must be rolled back after use, revert the application and keep the additive data tables. Any reverse migration on an exercised data-bearing database requires a separate explicitly reviewed data plan.
