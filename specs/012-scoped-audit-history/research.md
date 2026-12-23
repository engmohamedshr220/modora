# Design Decisions — P1.08

## Ownership

**Decision.** Workspaces owns workspace creation and settings audit entries. Use a Workspaces model and internal application functions. The Integrations module continues to own its event records.

**Rationale.** Both actions and actor memberships originate in Workspaces. The blueprint places audit in the shared workspace context. The [settings event contract](../009-workspace-settings/contracts/workspace-updated-event.md) explicitly reserves a separate audit record. Workspace audit and delivery have different consumers and retention policies.

**Alternatives considered.** A dedicated audit module may be appropriate when additional domains need a common policy. Reusing integration events would couple audit evidence to delivery and expose their broader payload.

## Transaction boundary and retries

**Decision.** Append synchronously through the Workspaces application after recording the corresponding integration event and before committing. Reuse the provisioning receipt, owner constraint and settings version check to handle retries. The creation audit constraint protects the one-per-workspace invariant at the database boundary.

**Rationale.** Both paths already coordinate their mutations and events in short PostgreSQL transactions. One local insert makes audit availability part of the outcome without extra I/O or a new retry protocol.

**Alternatives considered.** Signals obscure which change was authorized and committed. A worker or post-commit hook introduces an interval in which a successful mutation lacks audit evidence.

## Attribution and data minimization

**Decision.** Snapshot the actor membership UUID, the workspace and a closed list of changed field names. Use the existing operation timestamp and optional request correlation ID. Capture new operations only and ship no history reader in P1.08.

**Rationale.** This supports attribution with bounded, predictable data. A UUID snapshot requires no join to resolve a later role or status. The existing P1.08 roadmap item calls for recording history.

**Alternatives considered.** Full before and after snapshots would retain extra operational information. Backfilling from integration events cannot reliably reconstruct the changed field list for existing settings updates. A reader needs its own access, pagination and disclosure contract.

## Retention and write access

**Decision.** Entries have no automatic expiry in P1.08. Runtime application code exposes append only, and the workspace reference uses protective deletion behavior. A future product retention decision can define duration, authorized purge and rollout policy.

**Rationale.** Neither the roadmap nor the blueprint sets a retention period. History starts at rollout and its payload is limited. Application append-only behavior is the guarantee for this phase.

**Alternatives considered.** A fixed time-to-live would set policy without product evidence. Database privileges or triggers for stronger immutability can be evaluated with an explicit threat model and operational requirements.
