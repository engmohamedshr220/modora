# Public booking design decisions

P3 permits guest fulfillment data without a CRM record. A live platform session proves verified account identity. CRM matching affects only how the workspace organizes a customer, while the appointment stores the proof of booking ownership separately.

Use the P4.05 workspace lock and shared occupancy computation across public and private channels. Lock the verified session first when required, then the workspace. Recheck publication, entitlements, policy, and exact visible assignment after locking. Start durable idempotency before occupancy and customer writes so a valid retry observes the original receipt. Check occupancy before making customer changes. Commit the appointment, receipt and outbox events together.

Use an explicit visitor identity mode, immutable appointment confirmation status in the retry receipt, an approval deadline bounded by appointment start, and distinct public read versus write admission. A public GET is advisory and can become stale when configuration or occupancy changes.

The guest management code uses standard random bytes, domain-separated digest storage, and a later same-workspace constant-time comparison. Separating the idempotency key from that proof prevents a replay key from granting management access.
