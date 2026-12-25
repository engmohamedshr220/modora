# Data model

`ProviderSchedule` has UUID id, protected workspace/provider/location references, canonical weekly hours JSON, positive version and update timestamp. Unique on workspace, provider and location. The catalog application checks that the pair and active assignment belong to the workspace. The virtual unsaved schedule has version zero and an empty week.

`WorkspaceEntitlement` supports `appointment_booking` with a null unit limit. An operator enables it explicitly for the workspace. The transaction lock used for grants is the same workspace lock used for schedule writes.

The event contains the schedule identifier, workspace from the event envelope, provider and location identifiers, version, and update timestamp. It excludes identity credentials and private contact details.
