# Research: P9.02 Deal Pipeline

## Decisions

### Keep the bounded feature in the existing CRM module

- **Decision**: Put Deal, Pipeline, PipelineStage, and DealActivity in `apps/crm` and use the existing workspace shell and API transports.
- **Rationale**: P9.01 already established CRM entitlement, lead models, authority, admission, audit, event, and frontend patterns. The architecture lists CRM as the owner of leads, deals, pipeline, and follow-ups.
- **Alternatives considered**: A separate sales app or generic workflow engine would split one business capability and duplicate authority/integration behavior without an operational need.

### One deal per lead with database enforcement

- **Decision**: Each lead can be converted once. Add a unique protected `Deal.lead_id` relation and retain a compact idempotency receipt per caller and operation.
- **Rationale**: Concurrent member and credential requests must not duplicate an opportunity. Idempotency protects retries for one caller; uniqueness protects all callers.
- **Alternatives considered**: Allowing multiple deals per lead makes conversion semantics ambiguous and does not match P9.02's single lead-to-deal workflow.

### Project a default pipeline and persist on mutation

- **Decision**: Return a deterministic virtual version-zero configuration from reads when no pipeline row exists. Persist the default stages only within the first pipeline update or deal-conversion transaction while the workspace row is locked.
- **Rationale**: Existing workspaces can inspect defaults without a migration or a write-on-read; actual mutations remain atomic and unique workspace constraints protect initialization races.
- **Alternatives considered**: Materializing on every first GET adds a surprising side effect to a read; seeding every workspace in a migration writes unused tenant configuration.

### Stable stage codes and retained archived rows

- **Decision**: Keep immutable workspace-unique stage codes, stable stage IDs, fixed reserved `won` / `lost` terminal codes, and archive open stages instead of deleting them. Custom active open stages are ordered by a dense position.
- **Rationale**: Deals and history retain referential integrity when stages are renamed, reordered, or archived. Stable codes make events and integration data independent of editable labels.
- **Alternatives considered**: Deleting unused stages would lose historical identity; copying labels into every record would leak more presentation data into records and events.

### Replace pipeline configuration as one revisioned aggregate

- **Decision**: Expose one `PUT /v1/pipeline` containing the complete stage set and desired open ordering, guarded by a strong `If-Match` revision. Creation uses a stable client-provided slug; existing codes cannot change or be omitted.
- **Rationale**: One transaction and revision protect order, state and labels from partial saves and races. Occupied-stage validation can happen before any write.
- **Alternatives considered**: Separate create/rename/reorder/archive endpoints multiply revisions, race windows and partial UI workflows.

### Reuse explicit application permissions and append credential scope bits

- **Decision**: Add `deals:read`, `deals:write`, and `pipeline:write` to Workspaces role resolution and add corresponding CRM-specific Bearer scopes as new bits without changing existing assignments. Keep the CRM entitlement as the higher-level feature gate.
- **Rationale**: A credential can access leads without implicitly gaining deal or pipeline administration, and a read-only role cannot be authorized by UI visibility alone.
- **Alternatives considered**: Reuse generic `crm:read`/`crm:write` for all operations; this would not meet the requirement for explicit deal permissions or owner-only pipeline changes.

### Preserve single-transaction history, audit, event and retry behavior

- **Decision**: Activity, Workspaces audit, Integrations outbox event and idempotency result commit with each material mutation. Broker delivery remains on-commit through the existing recorder. A no-op stage request emits nothing.
- **Rationale**: This follows P9.01 and prevents visible state from diverging from history or event consumers.
- **Alternatives considered**: Post-commit writes can leave partial state; synchronously delivering webhooks while holding locks violates project transaction rules.

### Use a keyboard-operable stage board and explicit owner editor

- **Decision**: Build a list/column-style board with native buttons and a separate stage editor; use Stitch to explore a responsive design, then use existing components and API.
- **Rationale**: Allows stage changes and customization at mobile widths and with keyboard input without requiring a drag gesture.
- **Alternatives considered**: Drag-only Kanban would fail keyboard and narrow-screen acceptance. New design-system primitives are unnecessary.

## Dependencies and failure handling

- Workspaces owns authority, scope checks, permission declarations and audit actions. Integrations owns credential scope validation, idempotency storage and transactional outbox recording. CRM must call public application interfaces only.
- Redis admission happens before DB locks. PostgreSQL is required for row locks, unique constraints, and real concurrency tests. Dependency failures map to the existing safe `503 service_unavailable` response with retry guidance.
- No external services are needed. The same-origin private staging shell is used for end-to-end verification.

## Open decisions

None. The API, state model, authorization, retry behavior, and failure outcomes are specified in `spec.md` and `contracts/deals.md`.
