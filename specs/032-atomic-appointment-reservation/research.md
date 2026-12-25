# Design decisions

- Serialize reserve operations on the stable workspace row already used by Catalog, Customer and booking policy writes. Grab it before acquiring idempotency or appointment data locks. Recheck all appointment rules inside the transaction.
- Reuse P4.04 eligibility, local grid and bounded occupancy logic. For the write, evaluate the requested slot and its buffered span. Retain the selected timezone and occupied instants even if catalog or policy settings change later.
- The private operator create starts confirmed. Public approval behavior belongs to P4.07 and P4.08. Earlier tests can still seed appointment rows without a customer. Private create requires a scoped active customer ID.
- Reuse the domain-neutral integration idempotency service with a canonical UTC timestamp. Return its original success status and body on replay. Revalidate actor and entitlement before honoring a replay.
- Leave contact data in Customers. Capture only the customer ID on an appointment and exclude it from webhook payloads.
