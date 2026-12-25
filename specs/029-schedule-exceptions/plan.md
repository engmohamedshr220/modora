# Plan for breaks, holidays and scheduled exceptions

**Branch** `feat/appointments`  
**Specification** [P4.02](spec.md)

## Technical context and constitution check

Django, PostgreSQL and existing Catalog API conventions, plus React and TypeScript. Catalog retains schedule ownership. Pure domain functions resolve date precedence and interval subtraction. Application code coordinates scoped ORM access, version checks and events. API code handles date and identifier transport and does not import persistence. Existing workspace memberships and credential admission apply to both modes.

## Implementation

Expand the bounded provider week with recurring breaks. Store date overrides separately so reads touch only the requested date. Share the Catalog workspace serialization lock and existing schedule authority. Use the [contract](contracts/schedule-rules.md) and cover the [data model](data-model.md) with tests. Apply the sequence in [tasks](tasks.md).

The Stitch design guided the expandable rules editor, its date scope picker and the effective-hours preview in both locale directions. [Modora appointment scheduling design](https://stitch.withgoogle.com/projects/10084543633488553359)

## Specification analysis

T001 and T002 cover FR-001–004 with pure policy and synchronized writes. T003 and T005 cover transport, authority, and precedence verification. T004 and T006 cover FR-005 and the real browser acceptance criteria. The contract uses a date-local key, unchanged versions on no-ops, persistent versions on reset, and synchronous rejection of stale writes.

The live browser run exposed shared Catalog counters for reads and writes. The admission adapter uses a distinct counter for each configured action. The regression test exhausts reads and verifies that the first write still succeeds and the write limit still applies.
