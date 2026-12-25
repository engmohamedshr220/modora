# Plan for location-time availability

Booking generates candidate starts and subtracts occupied intervals. Catalog owns offering eligibility and reads schedules in bounded batches. The domain computes local starts and buffered UTC intervals without Django. Application code scopes data and orchestrates the query. The browser displays offset-bearing local times and consumes the same authorized API as a credential caller.

Persist the appointment occupancy fields in the Booking module so the real query can read reservations. This slice exposes reads. The next slice adds atomic create and the remaining slices introduce guarded transitions.

The Stitch availability design guided the paginated offering selection, local date, timezone, and visibly distinct offsets for repeated times. [Modora appointment scheduling design](https://stitch.withgoogle.com/projects/10084543633488553359)

[Data model](data-model.md) · [Research](research.md) · [API contract](contracts/availability.md) · [Verification](quickstart.md)

## Specification analysis

T001 and T002 cover FR-001 and the eligibility, schedule and storage inputs for FR-002–003. T003 and T004 cover guarded query, bounded windows, time-zone boundaries and response privacy. T005 covers FR-005. T006 and T007 verify open contract and end-to-end acceptance.
