# Feature Specification — P1.03 Recover Account Access

**Feature branch** `007-account-recovery`\
**Created** 2026-12-23\
**Status** Ready for planning\
**Roadmap** [P1.03 Identity and tenancy](../../docs/roadmap.md#p1--identity-and-tenancy)

## User Scenarios & Testing

### User Story 1 — Reset a forgotten password (P1)

As a signed-out account holder with access to my verified email inbox, I want to choose a new password so I can sign in to my existing Modora account.

**Why this priority** A forgotten password should be recoverable without creating a duplicate account or requiring help from a workspace owner.

**Independent test** Start from sign-in with a verified account and a test mailbox. Request a code, submit it with a new password and matching confirmation, then sign in with the new password. Repeat in Arabic and English.

1. **Given** a verified, active account, **when** the visitor chooses **Forgot password?** and submits its email address, **then** Modora acknowledges the request generically and sends a recovery code to the registered inbox in the selected language.
2. **Given** a current code and a new password that meets the existing policy, differs from the old password and matches its confirmation, **when** the visitor submits the reset, **then** Modora confirms the reset and directs them to normal sign-in. The new password signs in to the same account and the old password is rejected.
3. **Given** a current code and a mismatched or unacceptable new password, **when** the visitor submits the reset, **then** Modora explains how to correct the password and keeps the code usable until its original deadline.
4. **Given** a visitor using Arabic or English, **when** they complete recovery on mobile or desktop, **then** the request, reset, errors, confirmation, and emails use the selected language. They can complete the flow by keyboard and paste the code or use a password manager.

### User Story 2 — Recover from a missing or unusable code (P1)

As a visitor who missed the email or mistyped my address, I want to request another code or correct the address so I can finish the reset.

**Why this priority** Email delays and typing mistakes should be recoverable without changing credentials or disrupting active sessions.

**Independent test** Request a code, wait until it expires with a controlled clock, request a replacement, and complete the reset with the new code. Repeat with an address correction and a simulated mail interruption.

1. **Given** an incorrect, expired, superseded, or used code, **when** the visitor submits it, **then** Modora gives the same localized guidance to check the code or request another one. The attempt leaves passwords and sessions intact.
2. **Given** a request during the resend cooldown, **when** the visitor asks for another code, **then** Modora provides retry guidance and keeps the current code usable through its original deadline. Once a replacement is accepted for delivery, only the replacement can complete the reset.
3. **Given** a mistyped email address, **when** the visitor corrects it, **then** they can request a code for the intended address. The form clears the previous code and password fields, and the previous address's code cannot reset the intended account.
4. **Given** a service interruption that prevents acceptance of a request or completion of a reset, **when** the visitor submits the action, **then** Modora provides retry guidance and preserves any current code through its original deadline. If mail delivery fails after acceptance, the visitor can request a fresh code once eligible.

### User Story 3 — Protect existing accounts during and after recovery (P1)

As an account holder, I want recovery to protect my account from unsolicited changes and end all previous access after a successful reset.

**Why this priority** The reset entry point is public and a successful reset must restore control of the account across devices.

**Independent test** Open two signed-in browsers for account A and one for account B. Request recovery for account A in a signed-out browser and verify that all sessions still work. Complete the reset, then check both A browsers, the B browser, and the registered mailbox for A.

1. **Given** a verified active, pending, inactive, or unknown address, **when** a visitor submits an otherwise eligible request or resend, **then** the public acknowledgement and retry behavior reveal no account state. Only an active, verified account receives a recovery code.
2. **Given** two active sessions for account A and one for account B, **when** A completes recovery, **then** both A sessions lose access at their next authority check and B stays signed in. The reset creates zero sessions.
3. **Given** concurrent submissions of the same current code, **when** Modora resolves them, **then** at most one succeeds. The first successful reset invalidates any outstanding recovery code for the account.
4. **Given** a successful reset, **when** Modora records the change, **then** it schedules one private confirmation email to the verified address with instructions for reporting an unexpected reset. A rejected reset sends no confirmation.

### Edge Cases

- Surrounding email whitespace and letter case follow registration's comparison rules. Dots and plus tags remain significant. Delivery uses the registered verified address.
- A registration code cannot reset a password. A recovery code cannot verify registration or grant sign-in authority.
- If replacement is accepted first, the prior code is rejected. If reset completes first, a replacement from a request started before that reset cannot become usable afterward. The user can start a new recovery after the reset.
- Modora checks expiry using its own time. A submission at the exact deadline is rejected even if cleanup or email delivery was delayed.
- If the account becomes ineligible before reset completion, recovery leaves its password and status intact and shows the generic code failure.
- A failed reset leaves the password, sessions and unexpired current code intact. A sign-in attempt using the old password that overlaps with a committed reset cannot leave a usable session.
- Repeated recovery requests and incorrect codes can exhaust recovery limits. The account holder can still sign in with the current password under the ordinary sign-in rules.

## Requirements

### Functional Requirements

- **FR-001** Modora MUST offer **Forgot password?** from sign-in. A signed-out visitor MUST be able to request, resend and submit a recovery code with a new password and matching confirmation, correct the target email address, and return to sign-in after success.
- **FR-002** Modora MUST apply the existing platform email comparison rules and issue recovery codes only for verified, active platform accounts. It MUST send codes only to the verified address already associated with the account. Request, resend and retry responses MUST avoid revealing account existence or eligibility through public content or response timing.
- **FR-003** A recovery code MUST be private, valid only for password reset on its associated account, and usable once. It MUST expire 15 minutes after Modora accepts the request for delivery. Modora MUST give the same localized guidance for an incorrect, expired, superseded, consumed, wrong-account or wrong-purpose code, a missing challenge, or an account that is ineligible at completion.
- **FR-004** An accepted replacement MUST supersede the current code. A throttled or failed replacement request MUST preserve the current code and its deadline. After acceptance, a delay or retry in mail delivery MUST leave the code's deadline and current status unchanged.
- **FR-005** After verifying a current code, Modora MUST enforce the existing registration password policy, require a matching confirmation and reject the current password as a replacement. A password that fails these checks MUST leave the current code usable until its original deadline and show guidance for correcting the password.
- **FR-006** Modora MUST commit the password change, invalidate outstanding recovery codes, and revoke all existing platform sessions for that account as a single outcome. At most one reset may succeed with a given code, including concurrent attempts. A failed reset MUST leave account credentials and sessions intact. A successful reset MUST require normal sign-in and preserve the existing platform identity and other accounts' access.
- **FR-007** Modora MUST apply shared request, resend and submission limits per source, per canonical email address and across the platform. Resends MUST have a cooldown. Public retry guidance MUST be independent of account eligibility. When shared enforcement is unavailable, Modora MUST stop the affected recovery action. Recovery attempts MUST never lock the account or alter its sign-in state without a successful reset.
- **FR-008** Modora MUST protect recovery submissions from unauthorized cross-site actions. Only the intended recipient may receive the code by email. Modora MUST exclude passwords and recovery codes from URLs, responses, analytics and operational logs. A password MUST never appear in email.
- **FR-009** The flow MUST support Arabic and English, both reading directions, keyboard operation, visible focus and mobile and desktop layouts. Forms, feedback and instructions MUST be localized. Each email MUST use the language selected when its triggering action was submitted. Switching language MUST preserve the step and email address without requesting another code.
- **FR-010** Each committed reset MUST schedule one private confirmation email to the verified address with guidance for reporting an unexpected change. Failure to deliver the notice MUST leave the reset in effect and allow bounded delivery retries.
- **FR-011** Recovery MUST use the platform identity boundary. Workspace credentials and roles grant no authority over recovery operations or records. The reset changes only the account credential, its platform sessions and recovery records. Registration status, workspaces, memberships and entitlements retain their existing values. The feature exposes no workspace Developer API operation or outbound workspace webhook.

### Key Entities

- **Platform account** — The existing verified identity, its registered email and current credential.
- **Recovery challenge** — Temporary proof for password reset on one account, with an issuance time, deadline, requested language and current, superseded, consumed or expired status. It confers no signed-in authority.
- **Platform session** — The signed-in authority for one account. Recovery revokes every existing session for the recovered account at completion.

## Success Criteria

### Measurable Outcomes

- **SC-001** In all four combinations of English and Arabic at 320 and 1280 CSS pixels, complete the reset by keyboard using a code from the inbox and a matching new password. In each run, the new password signs in to the same account, the old password is rejected, and the reset creates zero sessions. Both emails use the selected language.
- **SC-002** In controlled checks, accept zero incorrect, expired, superseded, consumed, wrong-account or wrong-purpose code submissions. Reject the code at its exact 15-minute deadline. After a rejected password, mistyped address, delayed delivery or temporary service interruption, finish recovery with an eligible current code.
- **SC-003** In a three-browser check, revoke both existing sessions for the recovered account and preserve the other account's session. Under concurrent reset or old-password sign-in, accept at most one reset and leave zero usable sessions established with the old password. A failed reset leaves the current password and sessions usable. Verify one confirmation scheduled per committed reset and zero per failed reset.
- **SC-004** Compare requests and resends across all four account states in both languages. Each state gets the same acknowledgement and applicable retry guidance, and responses complete independently of a delayed mail delivery. Only the verified active account receives a code. Across two application instances, admit zero recovery actions above shared limits or during loss of enforcement.
- **SC-005** In boundary checks, reject unauthorized cross-site actions and attempted access through workspace credentials. Inspection finds zero passwords or codes in URLs, public responses, analytics or logs. Recovery changes zero workspace, membership, entitlement or registration records and emits zero workspace webhook events.

## Assumptions

- The first release supports self-service recovery for active accounts with access to the verified inbox. Changing the registered email, recovering without inbox access, reactivating accounts and signed-in password changes are outside this feature.
- Email codes follow the interaction used for registration. The 15-minute expiry is a proposed product default matching registration. The plan will set and document the exact limits, cooldown and retention before implementation.
- Recovery depends on [verified registration](../005-account-registration/spec.md), [account-scoped session revocation](../006-account-sessions/spec.md), the [bilingual shell](../003-bilingual-react-shell/spec.md), and transactional email. The hosted [P0.04 delivery gate](../004-ci-isolated-staging/tasks.md) remains open.
- The recovery safeguards follow the project's [session and rate-limit rules](../../MODORA_CODING_RESTRICTIONS.md#8-session-security) and established password-reset guidance. [OWASP Forgot Password Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html)
