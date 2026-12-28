# P9.02 Acceptance Walkthrough

Use disposable local PostgreSQL and Redis with a synthetic workspace A and workspace B. Enable CRM for both. Create leads in workspace A at workspace, branch, and department scope and at least one lead in workspace B. Configure one active Bearer credential and session accounts for owner, receptionist, provider, and a membership whose scope does not cover the branch lead.

## Lead conversion

1. Read A's pipeline and verify version-zero qualified, proposal, negotiation, won, and lost defaults without a persisted Pipeline row.
2. Convert the workspace-wide lead from the dashboard. Reload its lead and deal and verify the lead remains unchanged, Deal inherits scope and assignee, and exactly one DealActivity, Workspace audit record, and deal.created event exist.
3. Convert a department lead through Bearer API. Drop the client response and retry with the exact key and body. Compare the receipt, Location, and ETag; confirm no duplicate deal or side effects.
4. Race two member/session and Bearer conversions for one lead with distinct keys. Confirm one deal and one loser conflict. Confirm a second distinct request returns deal_already_exists.
5. Verify a read-only provider sees only visible deal data, cannot convert/move, a staff member outside the target scope sees generic not-found, workspace B cannot see workspace A, and denied cached dashboard data disappears.

## Pipeline, movement, and activity

1. Configure an open stage with English and Arabic labels, place it before Proposal, and verify version/ETag, audit, and pipeline.updated contain technical fields only.
2. Move a deal into the new stage, then back to Qualified and into Won. Check one version and one DealActivity per material move, plus one deal.stage_changed event per move. Request another stage from Won and confirm it is rejected with no side effects.
3. Attempt stale stage and pipeline updates from a second session and verify 412 with no state change. Retry a successful movement with the same idempotency key and verify the original response without extra activity/audit/event. Verify a current-stage no-op has no side effects.
4. Attempt to archive an occupied stage and verify a bounded conflict identifies only its code. Move all visible deals out, archive, restore, and verify historical stage codes and activity remain readable.
5. Traverse more than two deal and history pages. Verify stable order, no duplicates, bounded rows, constant query count, and no cross-scope entries.
6. Disable CRM, revoke membership/credential, and test cached and in-flight requests. Verify server denial and no stale private response is rendered.

## Required checks

- Run focused PostgreSQL transaction tests for duplicate conversion, stage movement, authority revocation, pipeline conflicts, and rollback injection at DealActivity, audit, event, and idempotency persistence.
- Run CRM, Workspaces, Integrations, plan-access, OpenAPI, migration-upgrade and staging contract suites, plus backend lint and migration drift checks.
- Run frontend format, typecheck, lint, build, focused Playwright, and the full E2E suite. Exercise both English LTR and Arabic RTL at 320px and 1280px with keyboard navigation.
- Run python3 scripts/verify-staging-local.py with disposable staging and the real same-origin browser flow. Verify synthetic data only and confirm teardown of temporary resources.
- Record exact command output, pass/skip counts, environment, and any unavailable gate in verification.md. Do not mark P9.02 complete if any acceptance gate is missing.
