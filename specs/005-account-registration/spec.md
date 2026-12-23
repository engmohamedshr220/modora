# Feature Specification — P1.01 Register and Verify an Account

**Feature branch** `005-account-registration`\
**Created** 2026-12-23\
**Status** Ready for planning\
**Roadmap** [P1.01 Identity and tenancy](../../docs/roadmap.md#p1--identity-and-tenancy)

## User Scenarios & Testing

### User Story 1 — Create a verified account (P1)

As a visitor, I want to register with an email address I control so I can use one Modora account when I later join or create a workspace.

**Why this priority** Registration establishes the platform identity used by sign-in and workspace provisioning.

**Independent test** Start as a signed-out visitor with access to a test mailbox. Request a code, submit it with a new password, and confirm the account is verified.

1. **Given** a valid email address with no account, **when** a visitor requests verification, **then** Modora acknowledges the request generically and sends a code in the selected language. A request alone creates no usable account.
2. **Given** a current code and a password that meets the stated policy, **when** the visitor completes registration, **then** exactly one verified platform account exists and the visitor sees confirmation. Workspace creation and access require later, separate actions.
3. **Given** a correct code and a password that fails the stated policy, **when** the visitor submits the form, **then** Modora explains the password requirement, leaves registration incomplete, and allows correction while the code remains valid.
4. **Given** a visitor using English or Arabic, **when** they complete the flow on mobile or desktop, **then** the form, errors, confirmation, and email use the selected language. Switching languages preserves the verification step and entered email.

### User Story 2 — Recover from a missing or expired code (P1)

As a visitor who missed my code or entered the wrong email address, I want to correct the address or request a new code so I can finish registration.

**Why this priority** Visitors need to recover from ordinary mistakes and email delays without support.

**Independent test** Let a challenge expire, request a replacement, and complete registration using the current code. Repeat with a corrected email address and a simulated delivery failure.

1. **Given** an incorrect, expired, replaced, or previously used code, **when** it is submitted, **then** Modora gives generic verification guidance and performs no account change.
2. **Given** a visitor eligible to resend, **when** Modora accepts a replacement request for delivery, **then** only the replacement code is current. Requests during the resend cooldown give retry guidance and leave the current challenge intact.
3. **Given** a mistyped address, **when** the visitor corrects it and requests a code for the intended address, **then** they can proceed with that address and a code associated with the other address cannot verify it.
4. **Given** a temporary failure that prevents the verification service from accepting requests, **when** the visitor requests or resends a code, **then** Modora gives the same availability and retry guidance for any eligible address. If delivery fails after acceptance, the visitor can request a fresh code once eligible.

### User Story 3 — Protect accounts and mailboxes from abuse (P1)

As an account holder, I want registration to protect my account details and credentials so another person cannot discover or change my account through the sign-up flow.

**Why this priority** Registration is public and must preserve existing accounts and protect recipients from repeated requests.

**Independent test** Compare requests for new and registered addresses, submit concurrent completion attempts, and exercise the documented limits across two application instances using test addresses.

1. **Given** a new, pending, or already registered address, **when** a visitor submits an otherwise eligible request or resend, **then** the visible acknowledgement reveals no account status. An existing account keeps its credentials and verification state and receives no registration code.
2. **Given** concurrent completion requests or duplicate submissions using the same address, including supported casing variants, **when** Modora resolves the requests, **then** at most one succeeds and exactly one account exists after a successful completion.
3. **Given** a request, resend, or verification limit is reached, **when** another attempt is made, **then** Modora enforces the same limit across application instances and gives safe retry guidance. When the shared limit cannot be enforced, Modora temporarily stops the affected action.
4. **Given** an eligible successful registration and a failed completion, **when** their user messages and operational records are reviewed, **then** no password or code appears outside its intended input or verification email. No workspace owner or workspace integration can read the account or verification records through this feature.

### Edge Cases

- Leading and trailing spaces and email casing variants represent the same address. Distinct addresses keep their dots and plus tags.
- A resend can race with verification. A completion accepted first creates the account once. A replacement accepted first invalidates the previous code. A retried delivery cannot make an older code current again.
- A failed replacement request leaves any existing valid code usable. A failed account write leaves no verified account and does not consume the code.
- A code submitted at or after its expiry is unusable, even if cleanup has yet to run. Pending verification grants no account privileges.

## Requirements

### Functional Requirements

- **FR-001** Visitors MUST be able to request an email verification code, complete registration with a current code and a new password, correct their email address, and request a replacement. These are signed-out platform identity actions with no workspace membership or workspace credential required.
- **FR-002** Modora MUST validate the email address and apply one consistent comparison rule for registration and verification. Surrounding whitespace and letter case do not distinguish platform accounts. Dots and plus tags remain part of the address.
- **FR-003** Modora MUST create the verified account, establish its initial password and consume the current code as one outcome. Before completion, pending verification confers no sign-in, role, or tenant access. A successful completion creates no session, workspace, membership, or entitlement.
- **FR-004** Modora MUST allow at most one platform account per comparison address, including under concurrent requests. Registration MUST never change an existing account, replace its password, or change its verification state.
- **FR-005** Verification codes MUST be bound to the requested address, private, time-limited, and usable for one successful completion. A newly accepted replacement MUST supersede the previous code. If Modora cannot accept the replacement for delivery, the prior code MUST keep its original validity.
- **FR-006** A syntactically valid, eligible request or resend MUST have the same public acknowledgement for new, pending and already registered addresses. Invalid, expired, replaced and consumed codes MUST have the same verification failure. Acknowledgement, failure and retry behavior MUST avoid revealing account existence. Registration MUST send no code for existing accounts.
- **FR-007** For each of requests, resends and verification submissions, Modora MUST enforce shared limits per requesting source and per target address. Resends MUST have a cooldown. When the shared limits are unavailable, the affected action MUST stop. Limits and cooldowns MUST provide retry guidance independent of account existence.
- **FR-008** Modora MUST explain password requirements before completion, reject a nonconforming password without consuming the code, and keep passwords and verification codes out of URLs, logs, operational diagnostics, and responses. A code is disclosed to the recipient in their verification email. Passwords and codes MUST be protected from anyone with unauthorized access to account or operational records.
- **FR-009** The form, errors, confirmation and verification email MUST be available in English and Arabic. The browser flow MUST support LTR and RTL, keyboard operation, and mobile and desktop layouts. Switching languages MUST preserve the current step and email address without sending another code.
- **FR-010** Registration and verification MUST remain private platform identity actions. Workspace credentials confer no authority over them or their records. This feature has no workspace Developer API operation or outbound workspace webhook event. The verification email is a private transactional message.

### Key Entities

- **Platform account** — A verified Modora user with a unique comparison email address, a credential, and a verification time. It is independent of memberships and workspace customer records.
- **Email verification challenge** — A temporary record of a request for one email address, its message language, expiry, and whether the challenge is current, superseded, or consumed. It confers no account access.

## Success Criteria

### Measurable Outcomes

- **SC-001** Complete registration from a fresh inbox in all four language and viewport combinations (English and Arabic at 320 and 1280 CSS pixels). Each run creates one verified account and zero workspaces or signed-in sessions. The flow is usable by keyboard at each viewport.
- **SC-002** In tests for an expired, incorrect, superseded or used code, accept zero invalid submissions. In the resend, corrected-address and temporary-delivery-failure tests, the visitor can complete registration using an eligible current code.
- **SC-003** In concurrent completion tests, at most one completion succeeds per new email address and exactly one account exists after a successful completion. In the existing-account tests, registration changes zero credentials or verification states and the visitor cannot distinguish the account states by acknowledgement.
- **SC-004** In the shared-limit tests, no application instance accepts attempts above the configured limits or when shared enforcement is unavailable. Inspection finds zero passwords or codes in URLs, responses or operational records and zero account records available to workspace integrations.

## Assumptions

- The first release uses email and a password. The visitor proves inbox access as part of the same action that sets the password. Phone verification and external sign-in providers are deferred.
- The proposed code lifetime is 15 minutes from issue. The implementation plan will specify rate limits, resend cooldown and retention to verify before release.
- P1.02 covers sign-in and sessions. P1.03 covers account recovery. P1.04 covers workspace provisioning. Account email changes and staff invitations are outside this feature.
- The flow depends on the [bilingual shell](../003-bilingual-react-shell/spec.md) and a transactional email sender. Specification can proceed while [P0.04 acceptance](../004-ci-isolated-staging/tasks.md) is open. The roadmap's P0 exit check remains a dependency for P1 delivery.
- See the [platform ownership model](../../docs/domain-model.md#3a-identity-tenancy-and-integrations) and the [identity contract boundary](../../docs/contract-conventions.md#1-channels-and-one-domain-path).
