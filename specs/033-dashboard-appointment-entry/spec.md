# Record an appointment from the workspace dashboard

**Branch** `feat/appointments`  
**Milestone** P4.06  
**Status** Locally verified

## Scenarios

1. An entitled owner selects an offering and date, picks an available time, and chooses an active workspace customer. The dashboard displays a confirmed appointment and refreshes availability.
2. On a daylight-saving fold, the owner can distinguish both times by their UTC offsets. The chosen instant is the exact value submitted to the reservation API.
3. If the selected slot is booked while the form is open, the owner sees an explicit conflict, receives refreshed slots, and can pick a different time.
4. If the response is lost, retrying the same reservation uses the same key and shows the prior committed appointment. The interface updates for workspace access loss and language changes.

## Requirements

- **FR-001** Extend the existing private availability editor with selectable times and an existing customer picker using bounded, active-only workspace pages.
- **FR-002** Submit the selected offering, customer and UTC start to the P4.05 reservation API with CSRF and a deliberate operation's idempotency key.
- **FR-003** Display confirmation and recover from conflicts and transport errors without duplicate bookings. Refresh availability from the backend after a successful mutation or slot conflict.
- **FR-004** Provide accessible AR/EN controls and direction, show the offset-bearing local summary, and preserve the existing scope and event boundary.

## Success criteria

- **SC-001** A real owner records an appointment using the form. The API detail matches the confirmation and the slot disappears.
- **SC-002** A real dashboard submit competes with a second API request for the same time. Exactly one wins and the losing path gets a conflict.
- **SC-003** Browser tests verify English and Arabic, scope, double-click protection, retry keys, conflict recovery, and the paginated customer picker.
