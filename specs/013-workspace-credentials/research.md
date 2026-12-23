# Design Decisions — P2.01

## Channels and scope

**Decision.** Integrations owns credential records and credential management. The dashboard uses a live browser session and Workspaces authority. Bearer authentication exposes self-inspection and a reusable application-level scope check. The only assignable scopes are `workspace_settings:read` and `workspace_settings:write`, independently selected. P2.08 wires those scopes into business operations.

**Rationale.** The [domain model](../../docs/domain-model.md#module-ownership) gives credentials to Integrations, and the [contract conventions](../../docs/contract-conventions.md#part-a--operations) distinguish the dashboard from the external channel. A credential carries its workspace identity independently of the session or membership of its issuer.

**Alternatives considered.** Bearer credential management would require a distinct delegation model. Enabling settings in P2.01 would take on P2.08's end-to-end work. Branch or department limits need actual branch and department authorities.

## Secret delivery and validity

**Decision.** Generate an opaque, prefixed token with `secrets.token_urlsafe(32)` and persist a unique SHA-256 verifier following the existing session-token pattern. Credentials expire after 90 days. Rotation transitions the predecessor to revoked and creates a new credential in one transaction. Require TLS on credential routes in deployed use and keep responses out of browser caches. [Python 3.12 secrets](https://docs.python.org/3.12/library/secrets.html), [OWASP REST security](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html), and [OWASP secrets management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html).

**Rationale.** A server-generated opaque token supports direct indexed lookup and an authoritative check on every request. The bounded lifetime and immediate replacement are explicit P2.01 defaults.

**Alternatives considered.** Recoverable secret storage conflicts with one-time disclosure. Self-contained tokens would still require a current revocation check. A grace window would keep a known old credential usable and introduce overlapping state.

## Retrying one-time delivery and recording history

**Decision.** Store a credential lifecycle entry atomically with the write. Use issue and rotation entries as metadata-only retry records. On exact replay return current metadata and `secret: null` with HTTP 200. Use an explicit exception to the general same-response replay rule. Use a separate private journal from the Integrations delivery `Event` table.

**Rationale.** The owner can recover from an ambiguous result with no duplicate and no redisclosed secret. The journal records restricted administrative transitions without adding them to the future webhook/replay surface. P1.08's initial audit actions are workspace creation and settings, so P2.01 preserves its narrow contract.

**Alternatives considered.** Persisting the original secret-bearing response would defeat one-time disclosure. Replacing a credential on each lost-response retry could invalidate a live integration. Keeping lifecycle history only in operational logs weakens transaction-level guarantees.

## Bounded reads and admission

**Decision.** Use the shared Redis atomic admission script with dedicated credential budget groups. Fail closed on Redis outage. Use signed workspace-bound cursors for owner lists and the primary database for credential authentication. [Django signing](https://docs.djangoproject.com/en/5.2/topics/signing/).

**Rationale.** Existing primitives support predictable bounds and consistent authority across instances. The current repository resolves trusted sources and enforces browser CSRF centrally. Use this feature's initial configurable budgets pending P2.03 tuning.

**Alternatives considered.** Per-process counters and positive authentication caches can diverge across instances. Offset pagination can shift as records are added. A new API gateway is unnecessary for the initial operations.
