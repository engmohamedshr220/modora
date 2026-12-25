# Data model

The existing `Appointment` gains nullable protected customer reference, stored IANA time zone and source. Private reservation writes require an active same-workspace customer and persist the current zone and either `dashboard` or `api`. A null customer keeps support for old occupancy rows and later approved guest bookings. New writes populate the existing half-open bounds, version, status and timestamps. No contact snapshots are required in this slice.

The migration copies the location time zone into existing rows and assigns their source `legacy`.

The integration idempotency record stores the canonical scoped request fingerprint and minimal reservation response. The event stores appointment ID, service/provider/location IDs, UTC start and end, status, and version. It contains no customer ID or contact information. There is no network call under the reservation lock.
