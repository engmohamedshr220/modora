# Quickstart: Reviewing and Publishing the Domain Foundation (P0.01)

**Feature**: `001-domain-foundation` | **Audience**: Product owner, reviewers, feature authors

This feature produces documentation, not code. "Running" it means walking through the review checks below. Each check maps to a success criterion in [spec.md](./spec.md).

## 1. Read in this order

1. [Domain model](../../docs/domain-model.md) for the glossary, ownership, ERD, lifecycles and solo clinic trace
2. [Operation conventions](../../docs/contract-conventions.md#part-a--operations) for authorization, errors, pagination and idempotency
3. [Event conventions](../../docs/contract-conventions.md#part-b--events-and-webhook-delivery) for the event envelope and delivery semantics
4. [research.md](./research.md): decisions, rejected alternatives, open decisions

## 2. Acceptance walkthrough

| Check | How | Pass when |
| --- | --- | --- |
| SC-001 Ownership | For each row in Ownership and access scope, confirm the tenant owner and narrower-scope columns | Every tenant record has a workspace owner and a narrower scope or an explicit indication that none applies. |
| SC-002 Lifecycle pairs | Explain each of the six pairs in Lifecycle pairs to a second reviewer using the glossary | Definitions agree with the local business examples and coding restrictions and with the architecture overview. |
| SC-003 Solo trace | Follow the ten steps in Solo clinic trace on the ERD | Every step maps to an entity and module. Platform provisioning precedes workspace operations. The trace requires no branch, staff or clinical field. |
| SC-004 Contract application | Apply the published conventions to cancelling a confirmed appointment and then cancelling it again. Also trace a new customer booking and a webhook delivery whose retries exhaust. | Both cancellation requests have a defined actor scope, state result, error outcome and event outcome. The booking commits both events together. Each webhook send has its own outcome and exhaustion leaves the event available for authorized replay. |
| SC-005 Readiness | Confirm open decisions (research.md) each name an owner feature | No unowned decision. `NEEDS CLARIFICATION` count is zero. |

## 3. Mechanical checks

```bash
# No unresolved markers in the published baseline
rg -n "NEEDS CLARIFICATION|TODO|TBD|\[FEATURE\]" docs/domain-model.md docs/contract-conventions.md

# No secrets introduced
gitleaks detect --no-git --source . --redact

# After publication: old proposed event names no longer appear outside this spec
rg -n "(^|[^[:alnum:]_])(booking\.(created|confirmed|declined|rescheduled|cancelled|completed|no_show)|contact\.(created|updated))" docs
```

The Mermaid diagrams should render without errors in a Markdown preview. Spot-check them in the editor or on GitHub.

## 4. Publication (done by `/speckit.tasks` → `/speckit.implement`)

1. Promote the glossary, ownership map, ERD, invariants, lifecycles and trace to `docs/domain-model.md`.
2. Merge both contract files into `docs/contract-conventions.md`.
3. Record ADR `docs/decisions/0002-domain-ownership-and-contract-conventions.md` covering the `integrations` module, provider/location/branch decisions, workspace context resolution and the transactional outbox. Add it to `docs/decisions/README.md`.
4. Update `docs/architecture.md` (add `integrations/`, link the new docs) and the contract coverage table in `docs/roadmap.md` (event names).
5. Update the P0.01 row and evidence log in `docs/project-status.md` with the review date and result.

## 5. Using these conventions in later specs

Every later feature spec should cite the glossary terms and conventions instead of redefining them, and state:

- Actor classes and the `<resource>:<action>` permissions it adds
- Required entitlement and branch/department scope
- Named transitions with allowed prior states
- Error codes beyond the shared catalog
- Event types and `data` fields
- Which operations require `Idempotency-Key`
