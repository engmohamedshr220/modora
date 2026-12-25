# Feature Specification — Isolated Sandbox, Test Data & Developer Quickstart

**Feature** P2.07 · **Branch** `019-sandbox-quickstart` · **Created** 2026-12-23 · **Status** Planned

## User Scenarios & Testing

### User Story 1 — Seed an isolated synthetic sandbox workspace (P1)

As an integration developer or reviewer, I want a single guarded management command that creates an isolated synthetic sandbox workspace, owner account/membership, and scoped API credential so I can test the Modora API locally without touching real customer data.

**Independent test.** Run `python manage.py seed_sandbox` with sandbox mode enabled; verify one synthetic workspace, active owner membership, and scoped credential are created, and the plaintext secret is printed **once** to stdout. Re-running refuses to run if sandbox mode is disabled (`CommandError`).

1. **Given** `MODORA_SANDBOX_ENABLED=1` (explicit opt-in guard), **when** `python manage.py seed_sandbox` runs, **then** it creates an isolated synthetic account (`sandbox+<slug>@example.invalid`), workspace (`Sandbox Workspace`), active owner membership, and one scoped `ApiCredential` (`workspace_settings:read`, `workspace_settings:write`), optionally recording one sample `workspace.updated` event.
2. **Given** `MODORA_SANDBOX_ENABLED` is unset or not `"1"`, **when** `python manage.py seed_sandbox` runs, **then** it exits non-zero with a clear `CommandError` before touching the database.
3. **Given** the sandbox already exists for the requested slug/email, **when** `seed_sandbox` is invoked again without `--reset` (or explicit new slug), **then** it never overwrites or prints existing secrets and fails cleanly or reports existing metadata without modifying unrelated workspaces.

### User Story 2 — Follow a runnable Developer Quickstart guide (P1)

As an external developer, I want a concise, accurate `docs/developer-quickstart.md` guide covering OpenAPI discovery, bearer self-inspection, workspace settings read/update, webhook subscription, HMAC-SHA256 signature verification, pagination, Problem Details errors, idempotency, and rate limits.

**Independent test.** Every `curl` command and the Python HMAC-SHA256 verification snippet in `docs/developer-quickstart.md` matches the live OpenAPI 3.1 contract (`/v1/openapi.json`) and executes cleanly against the sandbox.

### User Story 3 — Automate sandbox quickstart verification end-to-end (P1)

As a maintainer, I want an automated verification script `scripts/verify-sandbox-quickstart.py` that exercises the sandbox flow against real PostgreSQL, Redis, Celery, and a local HTTP webhook receiver, proving the quickstart stays working and cleaning up disposable data afterward.

**Independent test.** Run `scripts/verify-sandbox-quickstart.py` against local stack; confirm OpenAPI fetch, bearer self-inspection, workspace settings read/update (with `ETag`/`If-Match` and `Idempotency-Key`), webhook delivery receipt with valid `Modora-Signature`, and clean exit `0` with no leftover synthetic rows.

## Edge Cases

- `seed_sandbox` uses RFC 2606 `.invalid` email addresses (`sandbox-<id>@example.invalid`) so accidental SMTP delivery can never reach a real inbox.
- `seed_sandbox` never prints secrets into logs (`logging` calls contain only workspace UUID and credential UUID); plaintext secret prints once to stdout only when `--json` or human summary outputs it.
- `seed_sandbox` never deletes or modifies any workspace not tagged as synthetic sandbox data, and refuses to execute unless `MODORA_SANDBOX_ENABLED=1`.
- Quickstart HMAC snippet uses constant-time `hmac.compare_digest` over the exact raw request body bytes and validates timestamp tolerance (5 minutes), matching `docs/contract-conventions.md` Part B §6.
- `scripts/verify-sandbox-quickstart.py` creates disposable random credentials and deletes only its own created test artifacts (or runs inside an isolated disposable Compose stack).

## Requirements

- **FR-001** Add management command `apps/integrations/management/commands/seed_sandbox.py` guarded by `MODORA_SANDBOX_ENABLED=1`, delegating to application/bootstrap services rather than bypassing invariants.
- **FR-002** Create synthetic `.invalid` owner account, workspace, active owner membership, and scoped API credential (printing plaintext secret once, never logging it). Support `--with-sample-event` and `--json` flags.
- **FR-003** Write `docs/developer-quickstart.md` with runnable `curl` examples (OpenAPI, self-inspection, `/v1/workspaces/current`, pagination, Problem Details AR/EN, `Idempotency-Key`, rate limits, webhook endpoints) and a Python HMAC-SHA256 signature verification helper.
- **FR-004** Add `scripts/verify-sandbox-quickstart.py` verifying the sandbox quickstart end-to-end against real PostgreSQL, Redis, Celery, and a local loopback HTTP receiver (with explicit local test flag only), verifying valid `Modora-Signature` and cleaning up disposable data.
- **FR-005** Add unit tests in `apps/integrations/tests/test_seed_sandbox.py` covering guard rejection when `MODORA_SANDBOX_ENABLED` is unset, isolated creation, single-print secret handling, and no impact on existing workspaces.
- **FR-006** Add zero new database migrations and zero new runtime dependencies.

## Invariants & Permissions

- **Production safety guard:** `seed_sandbox` MUST fail fast when `MODORA_SANDBOX_ENABLED != "1"`.
- **Tenant isolation:** Sandbox workspaces are ordinary isolated workspaces with no elevated platform privileges; they cannot read or affect any other workspace.
- **No secret persistence:** Plaintext API credential and webhook signing secrets are never logged or written to disk by `seed_sandbox` or `verify-sandbox-quickstart.py`.

## Success Criteria

- **SC-001** `python manage.py seed_sandbox` fails closed when `MODORA_SANDBOX_ENABLED` is not `"1"`, and when enabled creates an isolated sandbox workspace with `.invalid` owner and prints one valid scoped credential secret once.
- **SC-002** `docs/developer-quickstart.md` accurately matches `/v1/openapi.json` and includes working `curl` examples plus a constant-time HMAC-SHA256 verification snippet.
- **SC-003** `scripts/verify-sandbox-quickstart.py` executes the end-to-end sandbox flow (incl. real webhook signature verification) and cleans up disposable data with exit `0`.
- **SC-004** `apps/integrations/tests/test_seed_sandbox.py` and `bash scripts/verify-backend.sh` pass with zero new migrations and zero new dependencies.

## Dependencies and Assumptions

- Builds on P2.01 (credentials), P2.02 (OpenAPI/Problem Details/pagination), P2.03 (rate limits/idempotency), P2.04 (webhooks), P2.05 (signed delivery), P2.06 (history/replay), and P2.08 (external bearer workspace settings — quickstart notes P2.08 once live).
