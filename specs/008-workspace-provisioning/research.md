# Research — P1.04 Workspace Provisioning

## 1. Platform entry point and authorization

Use browser-session `POST /v1/workspaces` and a private `GET /v1/workspaces/owned` that resolves ownership from the same session. The scope comes from the verified `PlatformAccount` UUID. Preserve the account and session expiry behavior from P1.02 and recheck the session under identity's credential lock on writes, including replay. The existing tenant-context route `/v1/workspaces/current` belongs to later workspace operations. Private onboarding does not require an existing tenant context or Developer API credential. [Platform conventions](../../docs/contract-conventions.md#1-channels-and-one-domain-path) · [Session service](../../apps/identity/application/sessions.py)

The platform session still identifies the same account and carries no role, workspace selection or permission claims. This feature grants and reads ownership from persisted workspace data. Tenant-context authorization and privilege-change rotation belong in the subsequent membership and role work. Rotating the session as part of creation would make a lost response invalidate the credential needed to replay it. [Engineering rules](../../MODORA_CODING_RESTRICTIONS.md#8-session-security)

## 2. Provision the minimum records atomically

Create a workspace with a unique owner, its active owner membership, a completed receipt and a single `workspace.created` event. The owner membership starts active as part of this creation. P1.06 owns the broader role model and permission matrix. P1.07 owns plan limits and entitlements. P3.06 owns template confirmation. Choose a single display name and explicit initial locale in the request. Seed EGP and Africa/Cairo for the first Egyptian pilot. Carrying locale in the request keeps a display-language toggle from changing a pending attempt. [Roadmap](../../docs/roadmap.md#p1--identity-and-tenancy) · [Solo clinic trace](../../docs/domain-model.md#solo-clinic-trace) · [Business examples](../../BUSINESS_EXAMPLES.md)

## 3. Serialize ownership and preserve retry semantics

Use a PostgreSQL transaction-level advisory try-lock keyed by account, operation and attempt. A duplicate that arrives before commit receives an in-progress response without waiting. Successful receipts are durable and account-scoped. Inside the same transaction use identity's credential-row lock to serialize distinct attempts, then enforce unique ownership in PostgreSQL. Keeping just the winning receipt bounds retention to one row per provisioning account, covers the minimum replay window and avoids expiring the ownership invariant. A server-side cache or a uniqueness check alone cannot provide both immediate in-flight feedback and the original response after a lost confirmation. [Idempotency conventions](../../docs/contract-conventions.md#8-idempotency) · [PostgreSQL 17 advisory lock functions](https://www.postgresql.org/docs/17/functions-admin.html#FUNCTIONS-ADVISORY-LOCKS)

## 4. Record the local event now

Use a small `integrations` recorder in the same transaction, as required by the workspace creation trace. The event contains the workspace ID, request ID, active owner membership ID and timestamps. Its payload is suitable for the later signed channel without storing personal contact details or display names in the event. The P2.01–P2.05 subscription and delivery stack can use this recorder later. The initial feature has no external subscriptions and defines no retrospective delivery. [Event conventions](../../docs/contract-conventions.md#part-b--events-and-webhook-delivery) · [ADR 0002](../../docs/decisions/0002-domain-ownership-and-contract-conventions.md)

## 5. Bound work and route it consistently

Reuse the current same-origin, CSRF and trusted proxy conventions. Give create requests a shared Redis budget per account and trusted source. This bounds new attempts, in-progress requests and replays even across server instances. Read uses an authenticated, indexed singleton lookup. Start with fixed one-minute windows of 10 requests per authenticated account and 60 per trusted source for local acceptance. Recalibrate for P2.03 with observed demand. Route both operations through Vite and local private staging so they reach Django through their normal entry points. [Engineering rules](../../MODORA_CODING_RESTRICTIONS.md) · [Current browser transport](../../apps/identity/api/session_transport.py)
