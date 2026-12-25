# Policy decisions

- The accepted clinic starter keeps public booking off and approvals on. Public timeout and change cutoff are configured by the owner. An inactive field may be unset.
- Persist policy in Booking and resolve service eligibility through the Catalog application boundary. Use the existing workspace lock to serialize catalog, schedule and policy mutations against future reservations.
- Default buffers are zero minutes. Service overrides can vary both values or inherit both. A persisted reset still increments the version to prevent version reuse.
- Pending deadline is the earlier of the configured window and the appointment start. Public changes require a future appointment and can occur through the configured cutoff, inclusively. Advancing instant arithmetic operates in UTC.
