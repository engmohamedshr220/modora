# Data model

`BookingPolicy` stores one protected workspace reference, the six policy values in the contract, a positive version and `updated_at`. An unsaved policy has version 0. Database checks protect the configured value ranges and prevent public enablement with missing prerequisites.

`AppointmentBuffer` has UUID, protected workspace and service references, nullable paired buffer values, positive version and updated_at. Unique workspace/service pair. Both null represents inherited buffers. A virtual inherited rule has version 0. The application layer validates the selected service through Catalog and scopes the row to the tenant.

Policy events contain resource ID, version and timestamp. A service-buffer event additionally identifies the service. They carry no contact information.
