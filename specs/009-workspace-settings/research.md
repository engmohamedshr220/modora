# Design Decisions for P1.05 Workspace Settings

## Keep management in the existing Workspace view

The roadmap places settings directly after provisioning. Business Examples §2 and its safe defaults table call for editable language, currency and time zone. The existing workspace columns and P1.04 browser view support that workflow. Keep creation input and receipts on the P1.04 contract. Use the existing owned lookup to discover the workspace and the scoped current workspace operation for settings. [Roadmap](../../docs/roadmap.md) · [P1.04 plan](../008-workspace-provisioning/plan.md)

The blueprint and roadmap leave the supported currency and time-zone lists open. Use the pilot choices in the specification and reuse the recorded P1.04 defaults. An exact allowlist provides choices the owner can select in either language and keeps validation independent of runtime time-zone catalogs. Broader catalog management and automatic preference inference can follow evidence from the pilot.

## Authorize the active owner on every settings operation

Use the existing live platform session plus the selected workspace and exact active owner membership. Bind these checks inside the workspace application use cases. P1.06 can generalize membership and role resolution without changing the workspace default rules. P1.07 will own entitlements. Keep the owner discovery operation on its P1.04 account-level contract. [Contract conventions](../../docs/contract-conventions.md#part-a--operations) · [Layer responsibilities](../../docs/architecture.md#layer-responsibilities)

## Require the version the owner reviewed

Issue one strong ETag for each saved representation and require a matching version on PATCH. Compare under row locks and advance the workspace's existing `updated_at` monotonically on an actual change. This supports existing workspaces without a backfill or revision column. Replaying a changed write against its old version cannot change state again. A browser that missed a response reads the latest state and can confirm matching values without resubmitting. A no-op uses the existing version. The P1.04 receipt is reserved for replay of creation. [HTTP Semantics §13.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.1) · [Additional HTTP Status Codes §3](https://www.rfc-editor.org/rfc/rfc6585.html#section-3)

## Persist an update event in the existing transaction

Record `workspace.updated` v1 through the integrations application, atomically with the saved change. The existing event schema supports repeated settings changes. Use one minimal settings snapshot and the acting membership ID. Signed delivery, external credentials and the published Developer API arrive in P2. P1.08 owns audit history. [Event conventions](../../docs/contract-conventions.md#part-b--events-and-webhook-delivery) · [P2 exit check](../../docs/roadmap.md#p2--developer-access-and-event-delivery)

## Apply write admission outside the transaction

Reuse the existing fixed-window Redis admission operation with separate settings keys and provisional owner/workspace and source budgets. Check live scope before charging the budget, then recheck authority under database locks. The read path uses indexed database lookups and remains available during a limiter outage. This bounds workspace row changes and event creation without holding locks across a network call. [Contract conventions for rate limits](../../docs/contract-conventions.md#10-rate-limits-and-resource-bounds)
