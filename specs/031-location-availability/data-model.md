# Data model

`Appointment` is a UUID-owned workspace record with protected service, provider and location references, `starts_at`, `ends_at`, `occupied_start`, `occupied_end`, status, nullable `approval_expires_at`, positive version and created/updated timestamps. Its check constraints enforce occupied bounds around a positive appointment duration, known status, positive version and a deadline at or before start for requested appointments. An index leads with workspace and provider and then occupied start. Initial states supported by the reader are requested, confirmed, checked_in, completed, no_show, cancelled, declined and expired. Adding the authoritative creator is P4.05.

Eligibility and local schedules remain Catalog-owned. Read the unique active appointment assignment and fetch its recurring hours, breaks and relevant provider and location date rules in a fixed number of queries.

An occupied span can cover a service of up to 24 hours and two buffers of up to 24 hours each. A database constraint enforces the resulting 72-hour maximum. Availability bounds the provider index scan on both sides and includes earlier starts that can still overlap the requested window.
