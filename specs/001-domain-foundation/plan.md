# Implementation Plan: Domain Vocabulary and Ownership Boundaries

**Branch**: `001-domain-foundation` | **Date**: 2026-12-21 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `specs/001-domain-foundation/spec.md` (Roadmap P0.01)

## Summary

This feature sets Modora's shared domain baseline before any scaffolding:

- A glossary that separates six lifecycle pairs
- A module ownership map for every first-release concept
- A conceptual ERD with workspace and branch/department scoping
- Operation and event contract conventions that all later features (P1+) must follow

The technical approach is documentation only. Phase 0 settles 19 design decisions ([research.md](./research.md)). Phase 1 produces the conceptual model ([data-model.md](./data-model.md)), the [operation conventions](./contracts/api-conventions.md), the [event conventions](./contracts/event-conventions.md) and a review [quickstart.md](./quickstart.md). Implementation publishes these to `docs/` with ADR-0002.

## Technical Context

**Language/Version**: Markdown (GitHub Flavored) and Mermaid diagrams. The model targets Python 3.12, Django and DRF, built in later features.
**Primary Dependencies**: None added by this feature
**Storage**: N/A (conceptual model; PostgreSQL is the target store from P0.02)
**Testing**: Review-based acceptance walkthrough (quickstart.md §2); `rg` marker checks; `gitleaks detect --no-git --source . --redact`
**Target Platform**: Repository documentation (`docs/`)
**Project Type**: Design baseline for a multi-tenant web application: Django modular monolith (`apps/`) plus a separate React frontend (`frontend/`), both at the repository root
**Performance Goals**: N/A for this feature. Conventions require bounded pagination (max 100) and indexed filters.
**Constraints**: No application code, infrastructure, or detailed endpoint payloads (FR-012). Administrative data only, no clinical fields (FR-010).
**Scale/Scope**: About 29 glossary terms, 8 owning modules (7 planned plus the new `integrations`), 21 entity ownership rows, 6 lifecycle diagrams, 2 contract documents

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

`.specify/memory/constitution.md` is an unratified template. Gates are taken from `AGENTS.md` §4–§5 and `MODORA_CODING_RESTRICTIONS.md` instead (research R0).

| Gate | Source | Pre-research | Post-design | Evidence |
| --- | --- | --- | --- | --- |
| G0 Ratified constitution | Spec Kit | N/A, substituted | N/A, substituted | R0. Follow-up: run `/speckit.constitution` before P0.02. |
| G1 Simplicity, no speculative infrastructure | AGENTS §4.1–2, §4.16; Restrictions §11 | Pass | Pass | No broker, event bus, generic base app or repository layer. One new module and an outbox, both justified below. |
| G2 Layer separation and modular boundaries | AGENTS §4.3–5; Restrictions §10 | Pass | Pass | data-model §2 module map; transitions only through guarded services (api-conventions §3, §9) |
| G3 Tenant scoping of every record, query, cache, task, media and credential | AGENTS §5; Restrictions §2, §10 | Pass | Pass | data-model §4 (every row has an owner); R8, R18; cross-tenant 404 |
| G4 RBAC and entitlements enforced on the backend | AGENTS §5 | Pass | Pass | R15; api-conventions §2 |
| G5 Booking conflict and capacity invariants | AGENTS §4.10; Restrictions §3 | Pass | Pass | Invariants I5–I6; separate appointment and capacity lifecycles |
| G6 Idempotency for critical operations | AGENTS §4.11; Restrictions §6 | Pass | Pass | R12; api-conventions §8 |
| G7 Booking and payment states separate; gateway-neutral | AGENTS §4.13, §5; Restrictions §7 | Pass | Pass | Lifecycle pairs; I8; payment lifecycle |
| G8 Short transactions; no locks across external calls | AGENTS §4.12 | Pass | Pass | api-conventions §9; events delivered after commit |
| G9 No secrets in code, logs or URLs | AGENTS §5 | Pass | Pass | I10; event-conventions §6–7 |
| G10 Bounded resources | AGENTS §4.8; Restrictions §1 | Pass | Pass | Cursor pagination, capped limits, minimal event payloads |
| G11 Verification with evidence | AGENTS §4.17–18 | Pass (review-based) | Pass | quickstart.md checks. No code exists, so no automated tests apply. |
| G12 Preserve existing functionality and data | AGENTS §4.19 | Pass | Pass | No application code or data exists yet |

**Result**: No unjustified violations. Planning may proceed to `/speckit.tasks`.

## Project Structure

### Documentation (this feature)

```text
specs/001-domain-foundation/
├── spec.md                      # Feature specification
├── plan.md                      # This file
├── research.md                  # Phase 0: decisions R0–R19 and open decisions
├── data-model.md                # Phase 1: glossary, ownership, ERD, invariants, lifecycles, trace
├── quickstart.md                # Phase 1: review walkthrough and publication steps
├── contracts/
│   ├── api-conventions.md       # Phase 1: operation conventions
│   └── event-conventions.md     # Phase 1: event and delivery conventions
├── checklists/
│   └── requirements.md          # Spec quality checklist
└── tasks.md                     # Phase 2 output (/speckit.tasks, not created here)
```

### Repository outputs (created during implementation)

```text
docs/
├── domain-model.md                                        # NEW: published from data-model.md
├── contract-conventions.md                                # NEW: published from contracts/
├── decisions/
│   ├── 0002-domain-ownership-and-contract-conventions.md  # NEW ADR
│   └── README.md                                          # UPDATE: ADR index
├── architecture.md                                        # UPDATE: add integrations/, link new docs
├── roadmap.md                                             # UPDATE: event names in contract coverage table
└── project-status.md                                      # UPDATE: P0.01 status and evidence
```

**Structure Decision**: Documentation-only change. No `apps/` or `frontend/` scaffolding (AGENTS.md §1: do not scaffold until requested). P0.02 creates the Django backend in `apps/`. P0.03 creates the React app (TypeScript, Vite, React Query) in the separate root folder `frontend/`. The frontend consumes the same `/v1` contracts as external clients (research R19). Durable outputs live in `docs/` because `specs/` is ignored by git (research R1).

## Phase Summary

| Phase | Output | Status |
| --- | --- | --- |
| 0 Research | [research.md](./research.md): 19 decisions, 17 owned open decisions, 0 `NEEDS CLARIFICATION` | Complete |
| 1 Design | [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md); agent context updated | Complete |
| 2 Tasks | `tasks.md` via `/speckit.tasks` | Next |

## Complexity Tracking

These are not violations, but they extend the planned architecture and need an ADR.

| Addition | Why Needed | Simpler Alternative Rejected Because |
| --- | --- | --- |
| New `integrations` module (credentials, endpoints, events, deliveries) | P2 needs a single owner for developer access and event delivery shared by all domains | Putting it in `workspaces` mixes tenant administration with delivery mechanics. Per-domain copies duplicate signing and retry logic. |
| Transactional outbox (Event row written in the business transaction) | The roadmap requires rollback to emit nothing, stable event IDs on retry, and replay | `on_commit` dispatch loses events on crash and cannot replay. A broker is unnecessary infrastructure. |
