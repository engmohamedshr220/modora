# Dashboard reservation contract

- The availability card keeps the appointment offering and local date controls. Each slot has an accessible selection control with its full local start and end including offsets. Show a dedicated `Record an appointment` region when a slot is selected.
- Page customers through `GET /v1/customers?limit=25&is_active=true` using the returned cursor for subsequent pages. Only the authorized workspace's active customer IDs can be selected. Show the customer name and available distinguishing contact information already exposed by the existing private dashboard.
- Submit through `POST /v1/appointments` with the existing session cookie, `Modora-Workspace`, CSRF and an `Idempotency-Key`. Use the [atomic reservation contract](../../032-atomic-appointment-reservation/contracts/reservation.md) unchanged. The user must choose a customer before submission.
- Prevent overlapping writes from the form. Treat 201 and valid original-response replay identically. Show the confirmation and refresh the slots without clearing the saved confirmation. Reusing the exact payload after an uncertain failure preserves its key.
- A `booking_conflict` shows an alert, clears the invalid time and reloads the available slots. The user can select another time for a new operation. Other errors use the existing workspace authority and localized error conventions.
