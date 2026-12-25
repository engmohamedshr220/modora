# Plan for atomic appointment reservation

Booking owns reservation transactions and response snapshots. It uses Catalog eligibility and effective schedules, Customers for active customer selection, Workspaces for authority and the stable workspace row lock, and Integrations for the durable idempotency record and transactional event.

[API contract](contracts/reservation.md) · [Data model](data-model.md) · [Research](research.md) · [Verification](quickstart.md)

## Specification analysis

T001 and T002 implement FR-001–002. T003 implements FR-003–004 and tests concurrent, failed and retried operations. T004 verifies contract drift. T005 exercises FR-005 and SC-003 through disposable staging, plus independent security review. P4.06 consumes the same session endpoint.
