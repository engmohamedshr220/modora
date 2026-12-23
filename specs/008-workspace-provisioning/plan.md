# Implementation Plan: Create One Owned Workspace with Safe Retries

**Feature** P1.04 · **Branch** `008-workspace-provisioning` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Add a private Workspace view to the signed-in account experience. Provision the workspace and its active owner membership in one PostgreSQL transaction with the creation event and retry receipt. Use the existing platform session, browser origin controls and Django CSRF protection. P1.04 records the first workspace event. P2 supplies the subscriber and signed delivery path.

## Technical Context

| Area | Decision |
| --- | --- |
| Language and stack | Python 3.12, existing Django/DRF, Redis client and PostgreSQL. React, TypeScript, Vite and Playwright. No new dependencies. |
| Storage | PostgreSQL is authoritative for ownership, membership, events and replay. Redis bounds create admissions across instances. |
| Surface | `/account/workspace`, `GET /v1/workspaces/owned`, `POST /v1/workspaces`, and a persisted `workspace.created` v1 envelope. |
| Testing | Isolated PostgreSQL migration and transaction tests, Redis admission tests, browser contract tests, Chromium fixtures, and live Chromium through the owned local stack. |
| Constraints | One owner record per account, one owner membership per workspace, no network calls under database locks, and no session extension from these operations. Existing hosted P0.04 acceptance remains the delivery gate. |

## Constitution Check

The Spec Kit constitution file is a template. Apply the repository's [AGENTS.md](../../AGENTS.md), [coding restrictions](../../MODORA_CODING_RESTRICTIONS.md), [layer responsibilities](../../docs/architecture.md#layer-responsibilities) and [contract conventions](../../docs/contract-conventions.md) as the project gates.

| Gate | Design check |
| --- | --- |
| Module ownership | Identity resolves platform actors, workspaces owns provisioning, and integrations owns event persistence. Cross-module operations use application interfaces. |
| Authorization | The session supplies the actor, owned reads are restricted to that account, and writes revalidate expiration, revocation and eligibility within the transaction. |
| Reliability | PostgreSQL unique constraints and locking enforce ownership and retries. Event and completion receipt share the business transaction. Redis calls precede locking. |
| Scope and privacy | The single-workspace view, errors and event carry only the documented fields. Browser state is held in memory. No public or Developer API provisioning surface. |
| Local verification | Acceptance checkpoints use the existing isolated database gate, real concurrency tests, Playwright and the local stack. Release evidence is separate. |

These checks also apply after design. The ownership and event additions follow the existing module boundaries and require no new infrastructure.

## Project Structure

### Documentation

`spec.md`, `research.md`, `data-model.md`, `contracts/`, `quickstart.md` and `tasks.md` in this feature directory. [Research](research.md) · [Data model](data-model.md) · [Browser API](contracts/browser-api.md) · [Browser UI](contracts/browser-ui.md) · [Event](contracts/workspace-created-event.md) · [Quickstart](quickstart.md)

### Source code

| Layer | Planned paths and responsibility |
| --- | --- |
| Identity application | `apps/identity/application/sessions.py` exposes `current_account_id(token)` and `locked_account_id(token)`. The latter requires the caller's transaction, uses the same credential lock as revoke/reset and validates live eligibility after locking. Both supply a UUID or raise the existing authentication/dependency outcomes. Preserve the existing session APIs. |
| Workspace domain and persistence | `apps/workspaces/domain/provisioning.py` owns name normalization and initial defaults. `apps/workspaces/models.py` and `apps/workspaces/migrations/0001_initial.py` define and constrain the three workspace-owned records. |
| Workspace application and infrastructure | `apps/workspaces/application/provisioning.py` owns the scoped read and provisioning transaction, using `apps/workspaces/application/ports.py` for admission and nonblocking lock operations. `apps/workspaces/infrastructure/rate_limits.py` and `apps/workspaces/infrastructure/locks.py` implement Redis and PostgreSQL details. `apps/workspaces/bootstrap.py` wires identity and integrations application entry points and the adapters. Reuse the existing fixed-window Redis script via `modora/redis_admission.py`, extracted from `apps/identity/infrastructure/rate_limits.py` without changing identity budgets or namespaces. |
| Integrations | `apps/integrations/models.py`, `apps/integrations/migrations/0001_initial.py` and `apps/integrations/application/events.py` provide the Event schema and application recorder `record_workspace_created`. |
| Workspace API | `apps/workspaces/api/urls.py`, `serializers.py`, `transport.py` and `views.py` handle URLs, JSON shape, error localization and application calls. Mount under `modora/urls.py`. Expose the existing cookie name and reuse the origin guard, trusted source and CSRF token endpoint. Extend browser response metadata and CSRF failure routing in `apps/identity/api/session_transport.py` for the two exact paths with lazy delegation of the workspace error response. Views and serializers depend on application types and wiring. |
| Frontend and local routing | `frontend/src/workspaces/api.ts`, `frontend/src/workspaces/WorkspacePage.tsx`, route/link in `frontend/src/App.tsx` and `frontend/src/session/AccountPage.tsx`, locale text/title in `frontend/src/i18n/messages.ts` and `frontend/src/i18n/document.ts`. Add proxy coverage in `frontend/vite.config.ts` and `deploy/staging/nginx.conf`. |
| Acceptance | `apps/workspaces/tests/`, `frontend/tests/workspace-provisioning.spec.ts`, `frontend/scripts/workspace-live.mjs`, `scripts/verify-backend.sh` and `scripts/verify-registration-local.py`. |

## Transaction and locking

1. Validate the request transport. Resolve a live account through identity before checking the write budget. Normalize the command and compute its fingerprint. The rate-limit check uses the stable account UUID and trusted source before opening the transaction.
2. In an outermost atomic block, take a nonblocking, exclusive advisory transaction lock on the scoped key. Compute a stable signed 64-bit integer from the first eight bytes of the SHA-256 digest of the UTF-8 string `modora:workspace.provision:<account-uuid>:<key-digest>` in big-endian order. Pass it as a bound parameter to `pg_try_advisory_xact_lock`. Return `idempotency_in_progress` if unavailable. The durable scope always uses the full account and digest. A collision at the transient lock can only cause a retry.
3. Use a transaction-local PostgreSQL lock timeout of two seconds, then acquire identity's credential lock and revalidate the token. Check the returned account matches the initially resolved UUID. The same credential row orders creation with reset, revocation and other creates by that account. Map a lock timeout (SQLSTATE `55P03`) to retryable `503` after rollback. Other database availability failures map to `503` and unexpected failures to sanitized `500`.
4. Check the receipt. Return the recorded body on exact replay or `idempotency_key_reused` on different input under the winning key. If the key is distinct and the account already owns a workspace, return `workspace_already_owned`. Otherwise insert the workspace, owner membership, event and receipt, in that order, and return 201 after commit.
5. Preserve database uniqueness even if a future account writer bypasses the standard lock. If insertion fails on the named workspace owner constraint, exit the rolled-back transaction and repeat steps 2–4 once with the same request to check the winning receipt or report ownership. Other integrity failures follow the unexpected-error path. No external I/O is needed on either transaction path.

## Design decisions

- The durable receipt holds one original response per account. New attempts against an existing workspace use the scoped overview to recover, and no failed or duplicate attempt adds a row.
- Session-based ownership is resolved on each request. The browser keeps the frozen retry command in memory across locale changes and uses a fresh owner lookup after page reload. The browser display language and the submitted default workspace language are independent after submission.
- Rate limit exhaustion returns `429` with the larger remaining Redis window if multiple budgets are exhausted. Redis failure closes create with `503`; the indexed owner read remains independent of Redis.
- Initially accept only the name and creation locale. Persist pilot defaults for currency and time zone so P1.05 can add management without changing the creation contract.

## Complexity Tracking

The two new Django apps implement existing module ownership. The lock adapter covers explicit in-progress behavior, while unique constraints and committed receipts enforce the invariant. The event recorder persists the existing event contract and requires no broker, subscriber, delivery job or generic repository.
