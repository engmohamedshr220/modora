# P9.03 Research and Decisions

## Workspace and module fit

- **Decision**: Extend `apps/crm`, use current workspace membership, organization scope, RBAC and CRM entitlement, and keep reminder delivery out of this milestone.
- **Rationale**: `docs/architecture.md` assigns CRM leads, deals and follow-ups to one domain. P9.01 established CRM authority and P9.02 established Deal scope and private history. `BUSINESS_EXAMPLES.md` describes assigned follow-ups and overdue tasks, while its notifications capability is separately configurable.
- **Alternatives considered**: A generic Tasks module or Celery reminder system would introduce new ownership and delivery semantics without a P9.03 requirement.

## Deal relationship and lifecycle

- **Decision**: Every Follow-up belongs to one visible Deal, carries a required current membership assignment, and has `open`, `completed`, or `cancelled` status. Deal stage transitions never mutate Follow-ups.
- **Rationale**: P9.01 explicitly defers follow-up scheduling, P9.02 makes the Deal the stable sales record, and the P9 exit check asks for a lead-to-deal-to-follow-up flow. Assigned membership identity remains for history when the membership is revoked; current availability is resolved at read/assignment time.
- **Alternatives considered**: Lead-only, standalone, or recurring tasks exceed the CRM sales workflow scope.

## Roles, scope and credentials

- **Decision**: Owners and receptionists manage visible follow-ups; providers read visible items and can complete only their own active, in-scope assignments. Add explicit credential scopes `follow_ups:read`, `follow_ups:write`, and `follow_ups:complete`, starting at the next unused bit. Raise the database scope-mask ceiling from `4194303` to `33554431`. Continue to require CRM entitlement and current actor scope.
- **Rationale**: Existing Workspaces permissions distinguish operational reads, owner/receptionist writes, and provider-owned actions. P9.03 explicitly requires integration grants and the existing public CRM assignee selector can validate active eligible membership against branch/department scope.
- **Alternatives considered**: Reusing `deals:write` for every follow-up operation would overgrant deal management to credential integrations.

## Due-time conversion

- **Decision**: Accept local wall time plus workspace zone; use Python `zoneinfo` to enumerate round-tripping `fold=0`/`fold=1` candidates. Reject no-candidate gaps; require an explicitly submitted valid UTC offset for two-candidate overlaps; store one UTC instant. Reject a request whose zone no longer matches current workspace settings.
- **Rationale**: A naive `datetime-local` value must not be interpreted in the browser machine's zone or silently choose a clock-change occurrence. Resolving against locked, current Workspace settings makes due instants deterministic.
- **Alternatives considered**: Accepting only a browser-generated instant loses an operator's intended wall time when their browser zone differs. Silently taking `fold=0` is unsafe for an ambiguous deadline.

## Idempotency, concurrency and side effects

- **Decision**: Require durable idempotency keys on create and material updates/resolution. Include method, route, resource ID, body and expected revision in the fingerprint. Re-authorize before replay. Use ETags for all state updates and serialize writes under Workspace then Deal then FollowUp locks. Write activity, audit, event and completed receipt in the same short transaction.
- **Rationale**: This matches the existing P9.02 CRM transaction and retry pattern and the AGENTS requirements for tenant-scoped durable idempotency, concurrency protection, short transactions and transactional events.
- **Alternatives considered**: In-memory deduplication or `select_for_update` on FollowUp alone cannot protect a retry across process restarts or preserve global workspace lock order.

## Queue and private history

- **Decision**: Use a signed opaque cursor bound to workspace, current actor/organization scope, status, assignee, Deal and stable `(due_at, id)` order. Store technical Follow-up UUID and action kind in DealActivity; omit title, due instant and assignee labels from activity, audit and webhook payloads.
- **Rationale**: This yields stable pages, keeps selection tenant-bound, and preserves useful private history without duplicating sensitive user-entered text into multiple stores.
- **Alternatives considered**: Offset pagination can skip or duplicate rows while work changes; copying action content into events expands privacy exposure.
