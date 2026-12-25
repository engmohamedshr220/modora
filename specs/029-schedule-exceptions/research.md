# Design decisions

- Pair-level breaks belong to the recurring schedule row and share its version. Weekly hours and breaks can be changed independently with an exact current version.
- Date overrides persist one versioned row per local date and scope. A reset stores an inherited state to prevent reusing an old ETag.
- Holiday declarations affect the location for one date. Their closure has precedence over extra hours for one provider. Custom provider hours represent the exact available windows for that day.
- Query a specific date by an indexed workspace, location, provider and date tuple. Read a location-wide row and provider row without scanning history.
