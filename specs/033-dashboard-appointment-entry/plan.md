# Plan for dashboard appointment entry

Extend the workspace availability card and introduce a focused reservation form for the selected slot. Reuse Catalog availability, Customers pagination, shared CSRF and Booking reservation. Keep eligibility, authority, conflicts, idempotency and events in the existing application services. Add the Customers route to the authenticated staging proxy so the dashboard can use the same API. No new business persistence is needed.

The Stitch design guided the inline form, offset-bearing summary, customer pagination, and distinct confirmation and conflict feedback in both locale directions. [Modora appointment scheduling design](https://stitch.withgoogle.com/projects/10084543633488553359)

[Browser contract](contracts/dashboard-entry.md) · [Data model](data-model.md) · [Verification](quickstart.md)

## Specification analysis

T001 and T002 cover the interface, transport, exact instant and per-intent key. T003 covers bilingual and failure regressions. T004 covers real browser plus API acceptance, including a reservation race. PostgreSQL and staging still exercise the P4.05 invariants.
