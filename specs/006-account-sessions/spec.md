# Feature Specification — P1.02 Sign In, Expire and Revoke Sessions

**Feature Branch** `006-account-sessions`\
**Created** 2026-12-23\
**Status** Implemented and locally verified\
**Roadmap** [P1.02 Identity and tenancy](../../docs/roadmap.md#p1--identity-and-tenancy)

## User Scenarios & Testing

### User Story 1 — Sign in to a verified account (Priority P1)

A registered user signs in with their verified email and password and reaches a private account page in their chosen language.

**Why this priority** Verified platform identity is the prerequisite for later workspace provisioning.

**Independent Test** Start with a verified account. Sign in from the home page or registration confirmation, reach the private account page, and reload it. Repeat in Arabic and English.

1. **Given** a verified, active account, **When** the user enters its credentials, **Then** Modora starts a fresh session and shows the user's own account page.
2. **Given** a wrong password, an unknown or pending address, or an inactive account, **When** a visitor tries to sign in with validly formatted input, **Then** the same localized failure gives no indication of whether an eligible account exists.
3. **Given** a signed-out visitor, **When** the visitor opens the private account page, **Then** the visitor is directed to sign-in and sees no private information. An already signed-in visitor opening sign-in may continue to their account.

### User Story 2 — Continue an active session and expire abandoned sessions (Priority P2)

A signed-in user can continue an active session. Modora ends an idle or old session even if a tab is still open.

**Why this priority** Signed-in access needs predictable server-enforced limits before it can authorize other features.

**Independent Test** Start with a signed-in account. Read its status passively, then use the visible action to continue the session. Verify both deadlines with a controlled clock.

1. **Given** a live session, **When** the user chooses **Stay signed in**, **Then** inactivity is measured from that action without moving the original absolute deadline.
2. **Given** a session at either deadline, **When** a tab checks status, tries to continue, or requests account data, **Then** Modora denies access and the user must sign in again.
3. **Given** a tab left open or reloaded, **When** it checks status, **Then** the check never extends either deadline. Returning to an expired tab does not reveal private account data after status is rechecked.

### User Story 3 — Sign out here or end all of my sessions (Priority P3)

A user can sign out of this browser or confirm that they want to end all sessions for their account.

**Why this priority** The user needs to end access from a shared or unavailable browser, and later account recovery needs the same account-scoped revocation behavior.

**Independent Test** Sign in as account A in two separate browser contexts and as account B in a third. Sign out of one A context, then use the other A context to end all A sessions.

1. **Given** two active sessions for the same account, **When** one signs out, **Then** only that session loses access. Repeating the same sign-out has the same effect.
2. **Given** multiple sessions for account A, **When** A confirms **Sign out everywhere**, **Then** all A sessions including the current one lose access immediately, and account B stays signed in.
3. **Given** a revoked session, **When** that browser tries to continue or access its account, **Then** Modora requires sign-in again. The user's credentials and registration remain intact.

### Edge Cases

- A device clock or a delayed cleanup run cannot extend server-side access.
- Canonical email spelling and password normalization follow registration. Leading or trailing password whitespace is significant.
- A malformed request, disallowed cross-site action or rejected credential attempt cannot start or change a session.
- Throttled sign-in returns a retry interval. A dependency outage gives recoverable guidance and never reports success for an uncommitted action.
- If another tab ends the session, the next authority check denies access. A simultaneous continuation and revocation cannot leave the revoked session usable.
- Baseline operational credentials and sessions confer no platform access. Registration completion remains a separate signed-out action.

## Requirements

### Functional Requirements

- **FR-001** Modora MUST validate the registered email and password of a verified, active platform account using the registration identity rules.
- **FR-002** Modora MUST give the same sign-in failure for an unknown, pending or inactive account and an incorrect password. Sign-in attempts MUST be subject to shared source, address and overall limits before expensive credential verification.
- **FR-003** Successful sign-in MUST establish a fresh server-managed session bound to exactly one platform account. An expired, revoked or unrecognized identifier MUST confer no access or influence the new identifier.
- **FR-004** Every protected action MUST verify the current session and account server-side before granting platform access. The protected account view MUST show only the caller's own account. The session grants no workspace authority.
- **FR-005** Session access MUST stop at 15 minutes of inactivity or 8 hours from sign-in, whichever comes first. Only an approved user action can refresh inactivity. Loading, reloading, background checks and language changes MUST leave deadlines unchanged.
- **FR-006** A user with a live session MUST be able to sign out of the current session and, after a confirmation, revoke all sessions for their own account. Revoked access MUST fail on every subsequent authority check. Session invalidation MUST support later credential resets and account suspension.
- **FR-007** Browser session changes MUST be protected against cross-site requests. Modora MUST keep passwords and session secrets out of page content, application-managed browser storage, URLs and diagnostics. Non-local browser traffic MUST use HTTPS and protected session cookies.
- **FR-008** Home, sign-in, the registration confirmation link and the protected account page MUST support Arabic and English, both reading directions, keyboard operation, visible focus and localized status/error text. Password entry MUST allow paste and password managers.
- **FR-009** Modora MUST keep registration, the public home and operational health available independently of platform session state. Sign-in MUST create no workspace, membership or entitlement.
- **FR-010** Automated verification MUST cover real server-side expiry, shared rate limiting, concurrent revocation, migration compatibility and browser acceptance. Expired session records MUST be eligible for periodic bounded cleanup, with expiry enforced independently of cleanup.

### Key Entities

- **Platform account** — The verified identity established by registration, with a linked credential.
- **Platform session** — A signed-in browser's authority for one account, with issue time, last qualifying activity, inactivity deadline, and fixed absolute deadline. Losing access does not change the platform account.
- **Sign-in admission** — A shared short-lived attempt budget by source, canonical address and for the platform overall.

## Success Criteria

### Measurable Outcomes

- **SC-001** In all four combinations of English and Arabic at 320 and 1280 CSS pixels, a keyboard user can sign in, view only their account and reload the page without signing in again. In each combination the account view is usable and directionally correct.
- **SC-002** In controlled-time checks, all requests at either exact expiry boundary are denied, the deliberate continuation moves only the inactivity deadline, and any number of passive reads leaves both deadlines unchanged.
- **SC-003** In a three-browser check with two accounts, current sign-out invalidates one session, and confirmed sign-out everywhere invalidates every session for the caller while the other account remains signed in. Concurrent continuation cannot restore revoked access.
- **SC-004** Every credential-rejection category produces the same public failure in each supported language. Cross-site or over-limit attempts and attempts during rate-limit service loss create zero sessions. Registration alone creates zero platform sessions.

## Assumptions

- P1.01 supplies verified accounts. P1.03 covers account recovery and password reset. P1.04 covers workspace creation. This slice contains the account view and session actions. Per-device inventory, MFA, remember-me, provider sign-in and workspace operations are deferred.
- The existing 15-minute idle and 8-hour absolute defaults apply. Multiple devices may each hold a session. In this slice the explicit **Stay signed in** action counts as activity after sign-in.
- Account-level browser actions produce no workspace webhook and expose no Developer API credentials. The hosted P0 acceptance gate and authorized staging requirement still govern delivery.
