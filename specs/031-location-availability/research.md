# Design decisions

- Date input is the location's civil date. Candidate starts follow a 15-minute local grid. Derive both folds by round-tripping local times through UTC and deduplicate identical instants.
- Project the bounded occupied envelope onto the relevant local schedules and merge contiguous open UTC minutes. This preserves elapsed minutes across forward and backward clock transitions and permits contiguous midnight schedules. A candidate fits when its complete buffered range is inside one continuous open UTC range.
- Query occupancy for the same workspace and provider across locations. Occupancy uses strict half-open overlap and live requested deadlines. Bound the query to the earliest to latest candidate occupancy envelope.
- Use one paginated list of eligible assigned service/provider/location triples with display labels. This avoids loading every catalog page in the availability editor.
- Require `appointments:read` and `appointment_booking` for both reads. Public access is separately gated in P4.07.
