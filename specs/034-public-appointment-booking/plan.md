# Public appointment booking implementation plan

Reuse Catalog's exact assignment and published profile reads, Customers policy and canonicalization, Identity's session verification, Booking's reservation and occupancy, and Integrations' transactional outbox and idempotency. Keep API adapters limited to request parsing, session/CSRF transport and response mapping. Record guest data in Booking and customer identity in Customers. Immutable appointment ownership is tied to the account or guest proof, independently of a CRM match.

Use the existing public profile list to build the eligible appointment selector and join provider assignment IDs to public service and location names. Fetch the public policy and actual slots from Booking. Show the appropriate identity choices before submission, explain offset and approval state, and preserve the key and guest code after a possibly committed response. Safe sign-in return accepts only a validated local profile route. Keep proof entirely out of URL, web storage and returned API receipt.

The Stitch design defines the offset-bearing slot controls, guest and account paths, pending receipt, private code and Arabic layout. [Public booking card](https://stitch.withgoogle.com/projects/10084543633488553359)

[Data model](data-model.md) · [HTTP contract](contracts/public-booking.md) · [Design decisions](research.md) · [Verification](quickstart.md)

## Specification analysis

The causal ordering is publication and policy, proof of caller, validated offering, atomic reservation and customer resolution, then receipt presentation. Account linking preserves P3 per-tenant uniqueness while anonymous input stays outside CRM. Both channels contend on the same workspace lock. Replay rechecks current public authority and skips the original allocation. The receipt and allowlisted event contain only appointment fields. Frontend and backend use staged same-origin proof. Database/API tests cover policy and races, browser tests cover the full receipt flow and access controls, and an independent reviewer checks all public authority paths before acceptance.
