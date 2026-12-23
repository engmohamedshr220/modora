# Data Model — P1.03 Recover Account Access

## Ownership and persistence

Recovery belongs to Identity. `PlatformAccount` provides the verified address and relates to its existing Django credential. `PlatformSession` retains its existing account relationship. Create `PasswordRecoveryChallenge` with migration `apps/identity/migrations/0003_passwordrecoverychallenge.py` depending on `0002_platformsession`. Use an additive migration with no backfill and no rewrite of account, session or registration rows. The reverse migration removes recovery records, including pending notification intents, so drain or accept that loss before any authorized reversal.

| Field | Type and invariants |
| --- | --- |
| `id` | Django default primary key |
| `account` | Foreign key to `PlatformAccount`, delete cascade |
| `generation` | Unique UUID. Changes at replacement and stays fixed through consumption and notice delivery. |
| `email`, `locale` | Verified recipient snapshot, max 254 characters, and `en` or `ar`. At reset store the verified recipient and reset submission's locale for the notice. |
| `encrypted_code` | Encrypted proof during code validity. Clear it on consumption and on expiry sweep. No password or raw code column. |
| `issued_at`, `expires_at` | Server timestamps, with `expires_at = issued_at + 15 minutes`. |
| `consumed_at`, `notice_expires_at` | Null while unconsumed. At reset set both, with notice expiry 24 hours after consumption. |
| `delivery_state` | `pending`, `leased`, `sent`, `failed` or `suppressed`. Meaning applies to the code until consumption and then to the notice. |
| `attempt_count` | Nonnegative and at most three. Reset it to zero when replacing a code or scheduling the notice. |
| `next_attempt_at` | Required in `pending` state and null in other states. |
| `lease_id`, `lease_until` | Both set only in `leased` state and null otherwise. |

Create a conditional unique constraint on `account` where `consumed_at IS NULL`. This gives one replaceable code slot even after expiry. Consumed rows stay separate and can finish delivery while a new code is pending. Add checks for ordered issue/expiry timestamps, paired consumption and notice deadline, empty ciphertext on consumed rows, valid locale and delivery state, bounded attempts and consistent lease/next-attempt fields. Index `(delivery_state, next_attempt_at)`, `(delivery_state, lease_until)`, `expires_at` and `notice_expires_at`.

## State transitions

| Trigger | State change and guarantees |
| --- | --- |
| Admitted request or resend with eligible unchanged snapshot | Create the unconsumed row or replace it in place with a new generation, protection context, recipient, locale and deadline. Reset mail state to pending and due now. |
| Ineligible or stale snapshot | Return the standard acknowledgement. Create no recovery row and leave any current row unchanged. |
| Successful reset | Update only the Django credential password, revoke sessions for the account, mark the current row consumed, erase ciphertext, store the reset locale and set the pending notice deadline in the same transaction. |
| Invalid code, unacceptable password, or rollback | Leave the credential and sessions intact. Keep the current generation and its original deadline when still valid. |
| Expiry | Reject proof at `now >= expires_at` independently of cleanup. The sweep suppresses expired code work and clears ciphertext. Remove rows at their active delivery deadline plus one hour. |
| Mail claim and result | Claim pending or expired-lease work in a short transaction. Commit before SMTP. Finish only for the same generation and lease. An earlier code claim cannot finish a newer generation or a notice. |

## Transaction and validation order

1. **Issue or resend** — Validate/canonicalize email, capture account and credential IDs, verified recipient and encoded password from the first account lookup, enforce shared admission, then prepare a generation and protected code. Use the same guarded lookup when no account exists. In a short transaction, lock the candidate credential first, then load the current account and lock the unconsumed recovery slot. Compare the snapshot and recheck current verification, active state, address and identity. Replace/create only if eligible and unchanged. Take the issue clock reading after acquiring locks. HTTP never publishes a mail job.
2. **Complete** — Validate/canonicalize email, enforce submission admission, read the current proof and credential, and verify the unconsumed generation, eligibility, code syntax, address, and encrypted context. Use only the verified recipient for password comparisons and policy. Normalize both entries with the registration NFC policy and preserve whitespace and case. Check confirmation, policy and reuse of the current password, and prepare the replacement hash outside the write transaction. Hold a prospective password error locally until the final proof recheck.
3. **Commit** — Lock the credential, then lock the recovery row. Re-read the platform account and compare the canonical email, verified recipient, credential ID, active state and encoded password with the snapshot. Verify that the same generation remains unconsumed, protected and before expiry using a fresh clock read. A proof failure wins over any prospective password error. For a valid replacement update only the credential password, invoke the existing `SessionService.revoke_account(account_id)` with the credential lock held, and convert the same row to a pending notice. Any write failure rolls back all changes. Sign-in already locks and rechecks the encoded credential before creating a session.
4. **Delivery and cleanup** — A worker or sweep locks only recovery rows and never acquires a credential lock after a recovery lock. Before code delivery, re-read current account eligibility and check the stored recipient; suppress stale or ineligible work. For a notice, use the verified recipient captured by the reset. Release locks before SMTP or broker I/O. Select due work and cleanup in bounded, indexed batches, and recheck generation, state, deadline and lease as needed before mutation. Claim deadlines come from `expires_at` or `notice_expires_at` according to phase. A code already handed to SMTP can arrive after replacement or reset, but it cannot regain validity.
