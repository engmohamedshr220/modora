# Design decisions

- Keep appointment entry inside the availability context so the selected service, provider, location, date and time remain visible.
- Use the existing active-customer cursor endpoint. Show one page at a time and clear selection when moving to a different page.
- Generate a random idempotency key for each deliberate payload. Keep it in memory across retries of that payload. A changed offering, customer or start establishes a new intent.
- Preserve explicit local offsets in all slot labels. Submit the exact UTC instant supplied by Booking.
- A successful reservation replaces the selected slot with a persistent confirmation and refreshes availability. A conflict clears the invalid selection, explains the rejection and refreshes the current date.
