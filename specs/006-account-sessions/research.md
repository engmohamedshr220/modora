# Research — P1.02 Account Sessions

## Keep platform sessions in identity

**Decision** Add a PostgreSQL `PlatformSession` related to the verified `PlatformAccount`. Keep standard Django auth users and database sessions available for framework and operational users. Use Python's `secrets.token_urlsafe(32)` to generate each browser credential and store only a SHA-256 digest of that random value. Use a separate host-only session cookie.

**Rationale** PostgreSQL already holds platform accounts and can revoke sessions under the same transaction as account credential changes. Separate platform authority preserves existing Django users, sessions and middleware and gives identity an explicit account-wide revocation operation. The digest keeps reusable browser credentials out of database rows. [OWASP session identifier and lifecycle guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) · [Django session backends](https://docs.djangoproject.com/en/5.2/topics/http/sessions/)

**Alternatives considered** Django's database session data alone would need an additional account index and distinct platform authorization checks. Redis as the session authority would put password lifecycle and revocation in different stores. Client-signed sessions would still need a server-side revocation store.

## Verify credentials with existing rules

**Decision** Look up the registration-canonical address and apply the existing NFC normalization to the presented password. Use Django's configured password verifier without a write callback and with one matching-cost dummy verification when no eligible usable credential exists. Enforce shared source, canonical-address and global limits before credential lookup or password hashing. Count all admitted attempts, including successful verification attempts. Reuse Redis admission's atomic fixed-window script and existing source trust boundary with a separate namespace.

**Rationale** Equal public failures and comparable password verification work mitigate account disclosure. Matching registration's rules supports existing accounts and avoids rerunning password-creation policy on sign-in. Keeping the expensive password check outside a short PostgreSQL lock avoids holding locks during hashing. The locked credential recheck prevents an in-flight check from using a password that has since changed. [OWASP authentication responses and throttling](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html) · [Django password management](https://docs.djangoproject.com/en/5.2/topics/auth/passwords/)

**Alternatives considered** Django username authentication would rely on the opaque internal username. A per-process limiter would give different results across replicas. Synchronously rewriting stored credentials at sign-in would add a write path that this feature does not require.

## Make activity and invalidation explicit

**Decision** Use strict server boundaries of 15 minutes idle and 8 hours absolute. Resolve passive reads without writing. Extend idle only on the explicit continuation action. Revoke by deleting session rows under the same account credential lock that serializes issuance and activity. Use a bounded Beat task for expired rows. A validly signed-in browser uses its current session or signs out before signing in again.

**Rationale** Passive browser behavior cannot keep an abandoned session alive. Account-wide revocation takes effect when its transaction commits and cannot be undone by a late touch. Each subsequent request checks authority even if a scheduled cleanup fails. Rejecting a redundant sign-in also avoids switching between accounts implicitly in an authenticated tab. [OWASP timeout and logout guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) · [Django PostgreSQL row locking](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#select-for-update)

**Alternatives considered** Sliding on every read would count automatic requests as activity. Short client timers alone could not enforce server-side access. A session inventory would require additional visibility, metadata and targeting policy.

## Protect same-origin browser actions

**Decision** Use Django CSRF middleware for login and other mutations, with a masked-token bootstrap response and a post-login CSRF rotation. Keep the session credential in a Secure, HttpOnly, SameSite=Lax cookie. Use a separately enabled HTTP configuration solely for the existing loopback development and private staging paths.

**Rationale** Django handles CSRF token validation and rotation. The exact accepted browser origin and trusted source handling reuse the existing identity proxy contract. An explicit loopback profile allows real browser checks in the current disposable topology. Production HTTPS acceptance stays with the delivery controls. [Django CSRF reference](https://docs.djangoproject.com/en/5.2/ref/csrf/) · [Django AJAX CSRF guidance](https://docs.djangoproject.com/en/5.2/howto/csrf/) · [MDN Set-Cookie](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie)

**Alternatives considered** Relying on DRF session authentication alone would not provide the required anonymous login CSRF check. Browser storage for the session credential would expose it to page JavaScript.
