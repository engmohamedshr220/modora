# P13.03 Verification

Status: **locally verified** on 2026-12-28. No production systems were accessed.

- The disposable `scripts/verify-backend.sh` gate passed 648 PostgreSQL-backed tests, migration checks, staging and OpenAPI contract tests, and the runtime and worker probes. This was an earlier implementation snapshot; subsequent privacy and test refinements were covered by the focused run below.
- A later isolated PostgreSQL 17 / Redis run passed 40 focused tests across room coordination, transfer and waitlist APIs, prior free/busy and coordination fixtures, and the P13 Exit Check. It included two-operator competition for one room and slot; transfer-versus-reservation races; grant revocation, expiry, membership and location scope changes during reads; consistent room snapshots; replay authorization; bounded queries; and coalescing overlapping partner rows into an opaque interval.
- `ruff check .`, `ruff format --check .`, `gitleaks detect --no-git --source . --redact`, and the 42 policy, OpenAPI and staging contract checks passed. Two unrelated pre-existing planning-document Python snippets were reformatted to satisfy the repository-wide formatting check.
- Frontend format, lint, typecheck and production build passed. The selected mocked Playwright regression suite previously passed 29 tests; the final three P13 browser tests also passed after the latest changes, covering Arabic layout, stale responses and authority loss. The local Node 22.11 version is below Vite's stated minimum; the build and browser tests nevertheless passed, with the existing large-chunk warning.
- `scripts/verify-staging-local.py` passed again after the final fixes with synthetic data and disposable local services, including the live P13 room query, waitlist promotion and transfer UI/API flow. The live test cancels its appointment so subsequent availability checks retain their original fixture state. The lead panel retries branch loading after an actual 429 using `Retry-After`; server rate limits remain enabled.
- An independent Sol review identified authorization and snapshot races, inactive-location waitlist handling, and stale frontend response handling. The fixes were covered by targeted PostgreSQL and browser regressions, and the reviewer approved the final changes.

## Spec Kit consistency check

`SPECIFY_FEATURE=072-rooms-transfers-waitlists` resolves the intended specification and task plan. FR-001 through FR-007 and SC-001 through SC-003 map to T001–T014. The room response bounds and streaming coalescing are recorded in the specification, plan, contract and tasks. The planned offering selector was reconciled with the existing catalog application interface, and the waitlist requires an active appointment service. The repository constitution file remains an unfilled template; the explicit AGENTS.md and architecture rules were used for the implementation review.

The full browser verification is local and uses synthetic fixtures; it is not production deployment evidence. No commit or deployment was performed.
