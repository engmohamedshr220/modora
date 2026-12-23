# Research — P1.03 Recover Account Access

## Proof, identity and browser contract

**Decision** Reuse the existing registration code generator, encrypted storage adapter, canonical email policy and 15-minute lifetime. Prefix the 24 URL-safe characters with `r_` so registration and recovery accept disjoint formats. Pass `recovery:<generation UUID>` as the encryption context and the canonical address as its existing address binding. The legacy registration context and data format stay compatible. Recovery delivers only to the current verified address of an active `PlatformAccount`. Pending registration has no platform account record. Operational Django users have no platform recovery authority.

**Rationale** The browser can paste the emailed code into the same-origin reset form. Its presence proves access to the verified inbox for this recovery operation. Its generation and address restrict use, and the existing infrastructure protects code storage. Reuse the existing CSRF bootstrap and session browser guards. [OWASP Forgot Password Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html)

**Alternatives considered** A reset link places a secret in a URL. A separate proof exchange adds an intermediate browser credential and server-side state. The selected form submits the code and replacement password together.

## Credential changes and races

**Decision** Capture the encoded credential from the first canonical account lookup at request entry and compare it again under the existing credential lock before issue or resend. Define request ordering by that first database observation. Admission still precedes code generation and writes. A request that observed a snapshot before a reset and reaches the lock after it gives the ordinary acknowledgement and makes no write. A new request that observes the post-reset credential can proceed under its own admission budget.

For completion, verify the code and prepare the normalized replacement hash before the short transaction. Perform current-password comparison through `SignInCredentials.verify_password`, which uses Django's `check_password` without a setter. Use the exact encoded credential and current generation as the snapshots rechecked under lock. Inside the transaction, recheck expiry and eligibility before returning any password-policy error. Update the Django credential, call `SessionService.revoke_account`, consume the code and turn the recovery row into a pending notice within the same transaction. [Django database transactions](https://docs.djangoproject.com/en/5.2/topics/db/transactions/) · [Django password management](https://docs.djangoproject.com/en/5.2/topics/auth/passwords/)

**Rationale** The credential lock and sign-in's existing locked hash recheck cover both sign-in/reset orderings. Exact proof and hash snapshots avoid introducing a new revision column or relying on clock order between application instances. Using a comparison without a hash setter preserves existing credentials on all rejected submissions.

**Alternatives considered** A dedicated recovery revision adds a data change and maintenance obligation to password writers. Timestamp ordering depends on clock precision and synchronization. Reusing the encoded credential snapshot avoids either dependency.

## Admission and response timing

**Decision** Use fixed windows via the existing atomic Redis admission script and namespace `modora:identity:recovery:v1`. Request and resend share delivery budgets and cooldown, so alternating them cannot bypass limits. Complete uses a separate budget. These are initial implementation defaults.

| Operation | Requesting source | Canonical address | Platform |
| --- | --- | --- | --- |
| Request or resend, combined | 12 per 3,600 seconds | 4 per 3,600 seconds and 1 per 60 seconds | 45 per 60 seconds |
| Complete | 20 per 900 seconds | 5 per 900 seconds | 40 per 60 seconds |

Apply the budgets to every validly formed submission, regardless of account state. Saturation returns the largest remaining violated window, with a minimum retry of one second. Each admitted attempt spends capacity even if its later write fails. The Redis outage response fails closed and leaves recovery and session state unchanged. Use keyed identifiers and the existing trusted-source boundary.

Apply a 150 ms minimum duration to admitted HTTP 202 outcomes using monotonic elapsed time measured from guarded handler entry. Generate and protect a code for every admitted send request, even if its snapshot is ineligible. Apply any remaining delay outside the transaction. Hold neither a credential lock nor a database transaction during padding. Keep broker and SMTP calls out of the browser request. Compare eligible, pending, inactive and unknown responses in both locales under controlled timing and delayed-mail conditions. The minimum is a starting threshold to verify and record in local acceptance. Normal runtime overruns remain measurable.

**Rationale** Shared admission limits per mailbox, per source and overall bound delivery and credential work. Uniform acknowledgements, comparable ordinary response paths, and the timing floor reduce observable differences without persisting contact information for unknown addresses. [OWASP Forgot Password Request guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html#forgot-password-request)

**Alternatives considered** Per-process limits miss parallel clients. An eligibility-scoped cooldown reveals account state. Persisting anonymous requests for every address adds more private retained data, and waiting for mail in the HTTP handler couples response behavior to delivery.

## Durable delivery, reporting and retention

**Decision** Keep one recovery table. A successful reset converts its challenge into a durable confirmation intent and clears the code. A later request creates a new unconsumed row, preserving the pending notice. Use a separate 15-second Beat entry on the existing scheduler. A sweep publishes generation UUIDs only and is the initial wake mechanism. A worker uses a 30-second claim lease, the existing 5-second SMTP timeout, at most three claims, and delay of 15 seconds then 45 seconds after failed attempts. A code can only be sent before its original expiry. Notices have a 24-hour deadline. Stop retrying when the next attempt would start at or after the deadline. Sweep up to 100 due and 100 expired or deletable rows per run. Clear expired ciphertext on sweep and remove code rows one hour after code expiry and notice rows one hour after their notice deadline.

Use a validated `PLATFORM_RECOVERY_REPORT_TO` support mailbox as the notice's `Reply-To`. Recovery enablement requires that setting and the existing valid mail/key configuration. The local Mailpit overlay provides `support@modora.test`. Production configuration and authorization remain release work.

**Rationale** Converting the row and revoking sessions in the same transaction gives one durable notice intent per reset. Lease ownership handles duplicate jobs and abandoned claims. An SMTP send that succeeded immediately before a worker stopped can be retried, so one intent does not guarantee one physical email under an ambiguous delivery outcome. A late code email cannot extend or restore proof validity.

**Alternatives considered** A separate global outbox adds scope to this identity feature. Immediate broker wakeup from `on_commit` puts a network dependency on the HTTP response. Inline email holds up the reset response and cannot make the notice durable across SMTP failure.
