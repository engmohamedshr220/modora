---
description: "Task list for P0.01 — Domain Vocabulary and Ownership Boundaries"
---

# Tasks: Domain Vocabulary and Ownership Boundaries

**Input**: Design documents from `specs/001-domain-foundation/`
**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Tests**: This is a documentation-only feature (FR-012), so there are no automated test tasks. Each story ends with a **review validation** task that runs the matching [quickstart.md](./quickstart.md) check and records evidence in `specs/001-domain-foundation/checklists/review.md`.

**Organization**: Tasks are grouped by user story. The three stories write to separate sections of shared documents, so their tasks on the same file run in sequence (see Dependencies).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on incomplete tasks)
- **[Story]**: US1 vocabulary, US2 ownership and access, US3 relationship map and contracts
- Paths are relative to the repository root `/Users/mohamedsherif/Desktop/Projects-SaaS/modora/`

## Source → destination map

| Source (draft) | Destination (canonical) |
| --- | --- |
| `specs/001-domain-foundation/data-model.md` §1–§7 + `research.md` open decisions | `docs/domain-model.md` |
| `specs/001-domain-foundation/contracts/api-conventions.md` | `docs/contract-conventions.md` Part A |
| `specs/001-domain-foundation/contracts/event-conventions.md` | `docs/contract-conventions.md` Part B |
| `specs/001-domain-foundation/research.md` R2–R5, R8, R13, R17, R19 | `docs/decisions/0002-domain-ownership-and-contract-conventions.md` |

---

## Phase 1: Setup

**Purpose**: Create the destination documents and the review evidence file.

- [X] T001 Create `docs/domain-model.md` with a title, a status line ("Accepted baseline for P1+ features; source spec `specs/001-domain-foundation/`"), links to `docs/architecture.md`, `docs/contract-conventions.md`, `BUSINESS_EXAMPLES.md` and `MODORA_CODING_RESTRICTIONS.md`, and empty headings in this order: Glossary, Lifecycle pairs, Module ownership, Entity relationship map, Ownership and access scope, Invariants, Lifecycles, Solo clinic trace, Open decisions
- [X] T002 [P] Create `docs/contract-conventions.md` with a title, a status line, links to `docs/domain-model.md` and ADR-0002, and empty headings "Part A — Operations" (sections 1–12 from `contracts/api-conventions.md`) and "Part B — Events and webhook delivery" (sections 1–8 from `contracts/event-conventions.md`)
- [X] T003 [P] Create `specs/001-domain-foundation/checklists/review.md` with one evidence table per success criterion (SC-001 to SC-005): columns Check, Reviewer, Date, Result, Notes

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Record the architectural decisions that every published section cites.

**⚠️ CRITICAL**: No user story publication can begin until the ADR exists.

- [X] T004 Write `docs/decisions/0002-domain-ownership-and-contract-conventions.md` following the format of `docs/decisions/0001-ai-development-environment.md` (Status: Accepted, Date: 2026-12-21, Context, Decision, Consequences, Alternatives). Cover research R2 (module ownership and the new `integrations` module), R3 (Provider vs Membership), R4 (Location vs Branch), R5 (unique owner), R8 (workspace context resolution and the `Modora-Workspace` header), R13 (transactional outbox), R17 (`appointment.*` / `capacity_booking.*` / `customer.*` event names) and R19 (React app in root `frontend/` consuming the same `/v1` API)
- [X] T005 [P] Add the ADR-0002 row (title, Accepted, 2026-12-21) to the index table in `docs/decisions/README.md`

**Checkpoint**: The ADR is citable, so story publication can start.

---

## Phase 3: User Story 1 — Agree on business terms (Priority: P1) 🎯 MVP

**Goal**: One shared bilingual vocabulary that separates concepts with different lifecycles.

**Independent Test**: A reviewer uses only the Glossary and Lifecycle pairs sections of `docs/domain-model.md` to explain the solo clinic setup and tell apart customer, booking, service, provider, location and workspace, with no conflicting definitions (SC-002).

- [X] T006 [US1] Publish the 29-term glossary from `specs/001-domain-foundation/data-model.md` §1 into the Glossary section of `docs/domain-model.md`. Add an "Arabic term" column (for example: Workspace = مساحة العمل, Customer = العميل, Appointment = موعد, Provider = مقدم الخدمة) for consistent UI copy, and mark each Arabic term "proposed — owner review"
- [X] T007 [US1] Publish the six lifecycle pairs table (ownership/membership, role/entitlement, customer/participant, appointment/capacity booking, booking/payment, event/delivery) into the Lifecycle pairs section of `docs/domain-model.md`
- [X] T008 [US1] Validate SC-002. Cross-check every glossary term against `BUSINESS_EXAMPLES.md` §2, §4, §5.1, `MODORA_CODING_RESTRICTIONS.md` §3, §4, §7 and `docs/architecture.md`. List any conflict found and how it was resolved, then record the result in the SC-002 table of `specs/001-domain-foundation/checklists/review.md`

**Checkpoint**: The vocabulary is published and reviewable on its own.

---

## Phase 4: User Story 2 — Establish ownership and access boundaries (Priority: P1)

**Goal**: Every concept has a workspace owner, an optional narrower scope, and defined reach for each actor class.

**Independent Test**: For every entity row, a reviewer can name the owning workspace, any branch/department scope, and what owner, member, public visitor and external client may do (SC-001).

- [X] T009 [US2] Publish the module ownership table and the platform-level (not tenant-owned) list from `specs/001-domain-foundation/data-model.md` §2 into the Module ownership section of `docs/domain-model.md`, citing ADR-0002 for `integrations`
- [X] T010 [US2] Publish the 21-row ownership and access scope table and its rule (cross-workspace or out-of-scope access is reported as not found; caches, tasks, media and credentials carry the workspace ID) from data-model §4 into the Ownership and access scope section of `docs/domain-model.md`
- [X] T011 [US2] Publish invariants I1–I12 from data-model §5, each with its verifying roadmap feature, into the Invariants section of `docs/domain-model.md`
- [X] T012 [P] [US2] Update `docs/architecture.md`:
  - Add `integrations/` (API credentials, webhook endpoints, events, deliveries) to the planned layout.
  - Extend the `catalog/` comment with locations, providers and professional profile.
  - Note that `frontend/` consumes the same `/v1` API.
  - Add links to `docs/domain-model.md`, `docs/contract-conventions.md` and ADR-0002 under the source-of-truth line.
- [X] T013 [US2] Validate SC-001. Confirm every row in the Ownership and access scope section has a non-blank owner and scope, then record the result in the SC-001 table of `specs/001-domain-foundation/checklists/review.md`

**Checkpoint**: Ownership and access boundaries are published and reviewable on their own.

---

## Phase 5: User Story 3 — Align the first domain map and contract conventions (Priority: P1)

**Goal**: An initial relationship map, proposed lifecycles and shared operation and event conventions, so later specs define consistent operations, errors, transitions and events.

**Independent Test**: A reviewer traces the solo appointment scenario through the ERD and applies the conventions to one successful and one failed change, stating actor scope, state result, error and event outcome (SC-003, SC-004).

- [X] T014 [US3] Publish both Mermaid ER diagrams (3a identity/tenancy/integrations, 3b catalog/customers/booking/money) and the "every entity carries a workspace reference" note from data-model §3 into the Entity relationship map section of `docs/domain-model.md`
- [X] T015 [US3] Publish the proposed lifecycle state diagrams (appointment, capacity booking, payment attempt, membership/credential/delivery) with their availability-consumption notes from data-model §6 into the Lifecycles section of `docs/domain-model.md`
- [X] T016 [US3] Publish the 10-step solo clinic trace table from data-model §7 into the Solo clinic trace section of `docs/domain-model.md`
- [X] T017 [P] [US3] Publish sections 1–12 of `specs/001-domain-foundation/contracts/api-conventions.md` into Part A of `docs/contract-conventions.md`. Fix relative links so they resolve from `docs/`, for example research references point to ADR-0002 or the spec folder
- [X] T018 [US3] Publish sections 1–8 of `specs/001-domain-foundation/contracts/event-conventions.md` into Part B of `docs/contract-conventions.md` (same file as T017, so run it after T017)
- [X] T019 [P] [US3] Update the "Developer contract coverage" table in `docs/roadmap.md`:
  - Replace `booking.*` with `appointment.*`, adding `appointment.checked_in`.
  - Replace `contact.created`/`contact.updated` with `customer.created`/`customer.updated`.
  - Replace `hold.created`/`hold.expired`/`capacity.changed` with `capacity_booking.held`/`capacity_booking.expired`/`occurrence.capacity_changed`.
  - Replace `invoice.issued` with `billing_record.issued`.
  - Add a link to `docs/contract-conventions.md` in the table's intro sentence.
- [X] T020 [US3] Validate SC-003 and SC-004. Trace data-model §7 against the published ERD. Then apply `docs/contract-conventions.md` to a new case: cancel a confirmed appointment (success: `appointment.cancelled`), then cancel it again (`409 invalid_state_transition`, no event). Record both results in `specs/001-domain-foundation/checklists/review.md`

**Checkpoint**: All three stories are published and independently reviewable.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Open decisions, consistency checks, drift prevention and the status ledger.

- [X] T021 Publish the open decisions table (17 rows, each with its owner feature) from `specs/001-domain-foundation/research.md` into the Open decisions section of `docs/domain-model.md` (FR-011)
- [X] T022 [P] Add a note at the top of `specs/001-domain-foundation/data-model.md`, `contracts/api-conventions.md` and `contracts/event-conventions.md`: "Superseded by `docs/domain-model.md` / `docs/contract-conventions.md` — edit the published docs, not this draft"
- [X] T023 Render-check every Mermaid block in `docs/domain-model.md`: extract each block to a temporary `.mmd` file and run `npx -y -p @mermaid-js/mermaid-cli mmdc -i <file> -o <file>.svg`. All 6 must render
- [X] T024 Run the quickstart mechanical checks and paste their output into the SC-005 table of `specs/001-domain-foundation/checklists/review.md`:
  - `rg -n "NEEDS CLARIFICATION|TODO|TBD" docs/domain-model.md docs/contract-conventions.md` returns no matches.
  - `rg -n "(^|[^[:alnum:]_])(booking\.(created|confirmed|declined|rescheduled|cancelled|completed|no_show)|contact\.(created|updated))" docs` returns no matches.
  - `gitleaks detect --no-git --source . --redact` reports no leaks.
- [X] T025 Update `docs/project-status.md`:
  - Set the P0.01 row status to Implemented (or Verified once the owner review in `checklists/review.md` passes), with Domain/runtime = Pass and API/Webhooks = Pass (conventions published).
  - Add an evidence log row dated with the review date, citing the branch, `docs/domain-model.md`, `docs/contract-conventions.md`, ADR-0002 and the check results.
- [X] T026 Set **Status** in `specs/001-domain-foundation/spec.md` from Draft to Implemented. Stage with `git add docs/ && git add -f specs/001-domain-foundation`, then propose the commit message `docs: publish domain model and contract conventions (P0.01)`. Commit only after the user approves.

  **Progress**: The spec is Implemented, the feature documents are staged, and the commit message is ready for review under AGENTS.md §7.

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (Phase 1)**: none
- **Foundational (Phase 2)**: after Setup. Blocks all stories because the published sections cite ADR-0002.
- **User stories (Phases 3–5)**: after Foundational
- **Polish (Phase 6)**: after all three stories

### User story dependencies

- **US1, US2 and US3** are logically independent: each publishes its own sections and has its own validation.
- **Shared file constraint**: T006, T007, T009, T010, T011, T014, T015, T016 and T021 all edit `docs/domain-model.md`. Run them one at a time, in ID order, to avoid conflicting edits (AGENTS.md §7). T017 and T018 share `docs/contract-conventions.md`, and T008, T013 and T020 share `checklists/review.md`.
- **Files that can be edited in parallel with domain-model work**: `docs/architecture.md` (T012), `docs/contract-conventions.md` (T017 → T018), `docs/roadmap.md` (T019).

### Parallel opportunities

- Setup: T002 and T003 in parallel with T001
- Foundational: T005 in parallel with T004, after the ADR title is fixed
- Across stories: T012, T017 and T019 run alongside the sequential `docs/domain-model.md` chain
- Polish: T022 in parallel with T023

## Parallel Example: User Story 3

```text
# While T014 → T015 → T016 edit docs/domain-model.md in sequence:
Task: "T017 Publish operation conventions into Part A of docs/contract-conventions.md"
Task: "T019 Update Developer contract coverage event names in docs/roadmap.md"
# Then T018 (Part B, same file as T017), then T020 validation.
```

## Implementation Strategy

### MVP first (User Story 1)

1. Phase 1 Setup → Phase 2 ADR
2. Phase 3 (US1): the glossary and lifecycle pairs alone already unblock consistent naming in P0.02 and P0.03
3. **Stop and validate** with T008 (SC-002)

### Incremental delivery

1. Add US2 (ownership/access), validate SC-001. This unblocks P1 identity and tenancy specs.
2. Add US3 (ERD + contracts), validate SC-003/SC-004. This unblocks P2 developer access and the P0.03 frontend client conventions.
3. Polish and update the ledger. P0.01 is done when `checklists/review.md` shows SC-001 to SC-005 passing.

### Single-agent recommendation

There are 26 small documentation tasks, many on one shared file. Per AGENTS.md §7 ("use one agent for simple tasks"), a single agent should do them in ID order. Parallel agents add coordination cost without saving meaningful time.

## Notes

- Publish content exactly as reviewed in the drafts. Wording fixes are fine, but any change of meaning must go back into `research.md` or the ADR first.
- No `apps/`, `frontend/`, migrations or code are created in this feature.
- Arabic glossary terms are proposals and need owner confirmation during T008.
