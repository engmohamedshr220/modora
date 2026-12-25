# Accept public appointment bookings under the workspace identity policy

**Branch** `feat/appointments`  
**Milestone** P4.07  
**Status** Ready for implementation

## User stories

1. A visitor to a published profile can see whether it accepts appointments, select a public service, provider and location, and see available times for that location's date. The visitor selects the exact offset-bearing time.
2. Where the workspace allows guests, a visitor books with a name and optional fulfillment email without creating or matching a CRM contact. The receipt shows the booking reference and a private code the visitor can save for future changes.
3. A verified platform account can book with its verified identity. The workspace's existing Customers policy determines whether a reliably matching contact is reused or a separate record is created. The appointment belongs to the account independently of the CRM contact.
4. When approval is configured, a new request holds its buffered slot until the configured deadline or the start of the appointment, whichever comes first. Other public appointments confirm immediately. After a lost response, repeating the same intent returns the original receipt.
5. A visitor whose time was taken receives a conflict and updated availability. A visitor can complete the flow in English or Arabic using a keyboard or a touch screen.

## Requirements

- **FR-001** Resolve public scope by a currently published slug and entitled workspace. Expose only eligible, active public Catalog assignments, existing Booking availability and a public-safe subset of the policy.
- **FR-002** Require an explicit guest or verified-account intent. Guard guest permission independently from appointment enablement. Verify signed-in identity from the platform session at commit and apply CSRF to browser submissions. Keep caller credentials, customer information and identity matches private.
- **FR-003** Share the existing buffered slot rules and workspace lock across private and public callers. Recheck publication, entitlements, booking policy, and exact assignment under the lock before mutating. Persist one appointment, a safe retry receipt, and one appointment-created event transactionally.
- **FR-004** Apply workspace approval and approval timeout values. A pending appointment occupies the slot strictly before its deadline. Availability returns the slot once the deadline passes if no other appointment or schedule rule occupies it.
- **FR-005** Use rate limits and no-store responses. Accept a caller-generated guest management code while persisting only its digest. Authorize an account's future changes by the verified booking account. Keep contact details and the code out of event data and receipts.
- **FR-006** Add an accessible bilingual profile booking form that uses actual server data, supports local time offsets, explains the approval outcome, and recovers without duplication or leaking credentials.

## Clarification recorded

The workspace configures public booking policy. P3 identity rules apply. Pending requests consume their slot until a configurable approval deadline. The workspace cutoff applies to public cancellation and rescheduling when those actions are enabled in P4.09 and P4.10.

## Acceptance criteria

- **SC-001** Anonymous English and signed-in Arabic visitors complete the real browser flow. The API and persisted state agree with the displayed confirmed or requested result.
- **SC-002** Automated tests cover cross-tenant and unpublished data, hidden or ineligible assignments, disabled entitlements or guest permission, verified session and CSRF, same-contact distinct and reuse policies, private payload boundaries, and safe retries.
- **SC-003** A real PostgreSQL public-versus-private race yields one appointment and one conflict. A pending appointment removes the same slot and expiry restores it when the schedule permits.
- **SC-004** Rate-limit, randomized guest proof, events, rollback and navigation flows pass automated checks and independent defensive review.
