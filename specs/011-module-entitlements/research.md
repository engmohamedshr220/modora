# Design Decisions for P1.07

## Representative modules

Use the existing keys `professional_profile` and `service_catalog`. Professional Profile exercises a module gate without a usage limit. Service Catalog exercises a finite allowance for total retained services. These keys belong to the upcoming P3 workflow and are already in the project's capability vocabulary. Numerical allowances in tests are synthetic. Commercial packaging remains open. See the [capability catalog](../../BUSINESS_EXAMPLES.md#4-shared-capability-catalog), [feature roadmap](../../docs/roadmap.md), and [open decisions](../../docs/domain-model.md#open-decisions).

## Ownership and storage

Workspaces owns a small entitlement record scoped by workspace and module. PostgreSQL enforces uniqueness and valid limit shape. Missing grants are closed. Use one optional integer limit field because each supported module has at most one limit dimension. New codes or dimensions will be designed with the first feature that uses them. An additive migration creates an empty table. Existing setup, discovery and settings are core workspace operations and keep their current contract.

## Role and entitlement ordering

The consuming use case owns actor authorization and the records affected by the action. It checks Identity and the required membership permission or credential scope, then invokes Workspaces through an application interface. This contract takes a workspace ID from that authorized scope and a module constant chosen by the consuming use case. The existing P1.06 owner checks continue to protect core settings. See the [layer responsibilities](../../docs/architecture.md#layer-responsibilities) and [contract conventions](../../docs/contract-conventions.md).

## Usage, contention and rollback

A future Service Catalog use case counts its own current retained records within the selected workspace. The Workspaces capacity check locks the corresponding entitlement row before reading usage. The consuming use case owns the transaction and persists the resource before commit. This gives each workspace and module its own serialization point with no derived counter to reconcile. A grant writer must update the same row so a consumer waiting for a change sees the new status and cap. Tests use a table created only in the disposable test database to verify actual cross-connection visibility and rollback.

## Product and error scope

The feature supplies a backend contract. It has no module workflow available to publish in this roadmap phase. Later callers map expected domain outcomes to the repository's problem codes and own any event for their committed resource change. Plan assignment, enablement workflows, dependency rules, commercial tiers and module actions are separate roadmap decisions. P1.07 does not require a product limit value to proceed.
