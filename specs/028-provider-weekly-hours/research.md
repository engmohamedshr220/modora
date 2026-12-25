# Design decisions

- Catalog owns weekly schedules under the accepted domain model. Booking will consume a Catalog application read, joining schedules with reservations at availability time.
- Represent a bounded week as normalized intervals on a single row. Replacing an entire week as one edit prevents partial writes.
- Catalog already serializes owner writes at the workspace row. Reuse that lock to resolve concurrent first writes and ensure assignment changes and schedule updates have a consistent order.
- Bind time zones to locations. Store wall-clock minutes, leaving DST handling to the availability slice.
- Keep existing catalog credential scopes. Add an explicit boolean appointment entitlement with a scope-aware grant path.
