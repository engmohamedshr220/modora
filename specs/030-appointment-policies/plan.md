# Plan for appointment booking policies

Django/PostgreSQL persists workspace policies and one optional override per appointment service. Booking owns policy and date arithmetic. Catalog exposes a scoped appointment service selector. API transports translate JSON and conditional headers. React uses the existing scoped same-origin fetch patterns. Workspace authority, credential scopes, entitlement and locking follow the accepted architecture and Modora coding restrictions.

The dashboard follows the Stitch policy design with separate workspace and service sections, explicit minute units, and right-to-left layout. [Modora appointment scheduling design](https://stitch.withgoogle.com/projects/10084543633488553359)

[Contract](contracts/booking-policy.md) · [Data model](data-model.md) · [Local verification](quickstart.md) · [Tasks](tasks.md)

## Specification analysis

T001 and T002 implement FR-001–004. T003 tests version, events, authority and default boundaries. T004 implements FR-005. T005 and T006 verify all acceptance criteria through a real browser flow and runtime contracts. P4.04 and later use the effective policy entry point.
