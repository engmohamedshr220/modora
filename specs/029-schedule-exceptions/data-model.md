# Data model

- `ProviderSchedule` gains bounded `weekly_breaks` JSON with the weekly-hours interval shape and empty default.
- `ScheduleException` has UUID id, non-null workspace and location, optional provider, local date, mode, hours, version and updated timestamp. A conditional unique constraint covers the location-wide row and another covers each provider row.
- Modes are `inherit`, `closed`, or `custom`. Custom stores one to eight same-day intervals and requires a provider. Inherited and closed states store an empty list. Version is positive for persisted rows, zero for the virtual inherited state.
- The application returns computed working ranges without saving them, combining catalog time zone, relevant schedule week, and the two relevant scope/date rows.
