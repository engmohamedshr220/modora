# Modora feature roadmap

[Progress and release evidence](project-status.md) · [Architecture and local engineering references](architecture.md)

Build reusable domain features in a modular monolith. Business examples exercise combinations of features. Every example advertised as available must work through the product and a documented Developer API with signed outbound webhooks. This requirement applies from the first release and supersedes any later integration phase in the original launch sequence.

The proposed first production scenario is a solo professional offering appointments, validated with a private clinic using administrative data only. P0–P5 define the first release path. P6 onward is a proposed priority order with explicit dependencies. Reorder independent work using pilot and waitlist evidence. Each phase can contain multiple releases.

## Feature delivery rule

1. Give each feature a stable ID. Write its English spec with actor, use case, invariants, allowed transitions, permissions, entitlements, failure cases and measurable acceptance criteria. Record unresolved business choices before coding affected behavior.
2. Define the UI actions, external operations, scopes and event schemas together. Apply the same domain services, scoped selectors and transaction rules across entry points. Keep credentials, account recovery and private administration behind their appropriate access boundaries.
3. Implement the smallest complete workflow. Include migrations, bilingual UI where applicable, OpenAPI, signed events, examples and tests in the same feature change. Reads use the events of the underlying state changes. Document any component that does not apply.
4. Run the relevant checks from sections 13 and 14 of the engineering rules. Record evidence against the feature ID. Review the complete scenario separately before publication.

## Delivery phases

### P0 — Engineering baseline

Start here. Define the first use case before scaffolding. Each item below gets its own spec and acceptance tests.

- **P0.01** Domain vocabulary, ownership boundaries, initial ERD and contract conventions
- **P0.02** Local Django, PostgreSQL, Redis and worker runtime
- **P0.03** React shell with Arabic, English and bidirectional layout
- **P0.04** CI, migrations, integration test database and isolated staging

**Exit check** — A clean checkout builds, migrates and runs a smoke test through CI.

### P1 — Identity and tenancy

Requires P0. Enforce access rules from the first protected operation.

- **P1.01** Register and verify an account
- **P1.02** Sign in, expire and revoke sessions
- **P1.03** Recover account access
- **P1.04** Create one owned workspace with safe retries
- **P1.05** Manage locale, currency and time zone
- **P1.06** Resolve membership and role permissions
- **P1.07** Check module entitlements and limits
- **P1.08** Record scoped audit history

**Exit check** — Concurrent provisioning produces one workspace. Membership elsewhere preserves ownership rights. Revoked sessions and unauthorized access fail.

### P2 — Developer access and event delivery

Requires P1. Prove the shared integration path with workspace settings before adding booking.

- **P2.01** Issue, scope, rotate and revoke workspace credentials
- **P2.02** Publish versioned OpenAPI, error and pagination contracts
- **P2.03** Enforce shared rate limits and idempotent writes
- **P2.04** Manage endpoint subscriptions and signing secrets
- **P2.05** Persist committed events and retry signed deliveries
- **P2.06** Inspect failures and replay authorized events
- **P2.07** Provide isolated sandbox, test data and developer quickstart
- **P2.08** Integrate workspace settings end to end

**Exit check** — A sandbox client reads and updates authorized settings via /v1/workspaces/current and verifies workspace.updated. Rollback emits nothing. A revoked client loses access. A failed delivery retries with the same event ID.

### P3 — Business setup

Requires P2. Build each capability with its API and events in the same iteration.

- **P3.01** Manage a professional profile
- **P3.02** Configure a service location
- **P3.03** Define services, price and duration
- **P3.04** Assign providers to services and locations
- **P3.05** Manage scoped customer contacts and identity rules
- **P3.06** Save, resume and confirm onboarding with eligible modules
- **P3.07** Preview, publish and unpublish a public profile

**Exit check** — A solo owner configures a real service without fake records. An integration reads the published offering and receives changes. Drafts stay private.

### P4 — Appointment scheduling

Requires P3. Specify customer identity, approval, cancellation and hold rules before implementing affected transitions.

- **P4.01** Set weekly provider hours
- **P4.02** Apply breaks, holidays and exceptions
- **P4.03** Configure buffers and booking policies
- **P4.04** Query availability in the location time zone
- **P4.05** Reserve an exclusive appointment atomically
- **P4.06** Record an appointment from the dashboard
- **P4.07** Accept public bookings under the selected identity policy
- **P4.08** Confirm or decline eligible requests
- **P4.09** Reschedule without losing the original slot on failure
- **P4.10** Cancel and release availability once
- **P4.11** Record attendance, completion and no-show
- **P4.12** View calendar and booking history
- **P4.13** Send authorized transactional confirmations

**Exit check** — Race UI and API requests for one slot on PostgreSQL. Exactly one eligible request succeeds. Verify every committed transition at a test receiver and reconcile against the API.

### P5 — First production release

Requires P0–P4 for release. Prepare marketing and operations alongside earlier work.

- **P5.01** Show daily bookings and next actions
- **P5.02** Manage plan access and enforce usage limits
- **P5.03** Operate support and administration with audited access
- **P5.04** Publish bilingual landing page, availability labels and opt-in waitlist
- **P5.05** Measure onboarding and first completed booking
- **P5.06** Exercise alerts, backups, restore and rollback
- **P5.07** Run the solo appointment scenario through UI and external client
- **P5.08** Deploy an authorized release and verify production health

**Exit check** — Publish only the verified scenario after its release record passes. Plan pricing, trial terms and payment collection require a commercial decision.

### P6 — Teams and locations

Requires P5. Extend the same appointment workflow.

- **P6.01** Invite and revoke staff
- **P6.02** Scope roles by branch and department
- **P6.03** Coordinate schedules across authorized locations

**Exit check** — Revoke a receptionist during use. Access and future deliveries respect scope. Shared provider conflicts reveal no other tenant details.

### P7 — Exclusive resources

Requires P4 and the release checks below.

- **P7.01** Register bookable resources
- **P7.02** Reserve rooms, courts or equipment with required providers

**Exit check** — A conflicting resource prevents the entire reservation. Verify a venue workflow.

### P8 — Capacity reservations

Requires P3 and shared booking policies from P4.

- **P8.01** Define departures or session occurrences
- **P8.02** Reserve quantities with expiring holds
- **P8.03** Confirm, expire or release seats atomically

**Exit check** — Concurrent requests cannot oversell the final seats. Verify an event or training session.

### P9 — Sales workflows

Requires P3. Combine with P8 for travel sales.

- **P9.01** Capture leads — implemented; see the [verification report](../specs/057-lead-capture/verification.md).
- **P9.02** Move deals through a pipeline — implemented; see the [verification report](../specs/058-deal-pipeline/verification.md).
- **P9.03** Assign follow-ups — implemented; managers create, reassign, reschedule, and cancel deal-linked tasks; providers read in-scope tasks and complete their own assignments. Bilingual cursor-paged queue, signed UTC due instants, transactional activity/audit/events; see the [verification report](../specs/059-sales-follow-ups/verification.md).

**Exit check** — Verified lead-to-deal-to-follow-up conversion, provider handoff and completion, queue removal, tenant isolation, and private activity history in disposable staging.

### P10 — Payments and billing

Requires P2 and a supported payable operation. Verify official provider contracts first.

- **P10.01** Initiate provider-neutral checkout — locally verified (provider-neutral `PaymentService`/`PaymentReference`/`PaymentGateway`, `SandboxGatewayAdapter` enabled via `PAYMENTS_SANDBOX_ENABLED`, honest fail-closed `XCashAdapter`/`EasyCashAdapter` awaiting official provider docs); see [spec](../specs/060-provider-neutral-checkout/spec.md).
- **P10.02** Verify provider callbacks and reconcile unknown outcomes — locally verified (constant-time HMAC webhook receiver, durable deduplication, `late_payment_review_required` flagging, 60s Celery Beat reconciliation sweep); see [spec](../specs/061-payment-callbacks-reconciliation/spec.md).
- **P10.03** Handle refunds — locally verified (separate `Refund` aggregate bound to original gateway/merchant, lock-ordered cumulative refund guard, owner-only `payments:refund`, 3-phase lock-free refund); see [spec](../specs/062-payment-refunds/spec.md).
- **P10.04** Issue billing records — locally verified (`apps/billing` invoices/receipts/dues/credit notes, sequential numbering, integer minor-unit math, printable bilingual AR/EN view, cross-module `settlement.py`); see [spec](../specs/063-billing-records/spec.md).

**Exit check** — Locally verified: duplicate callbacks cannot double-charge or un-void expired/voided billing records, and outbound webhook events fire independently of inbound callbacks. Live XCash / Easy Cash integration remains gated on official provider API documentation.

### P11 — Menus and orders

Requires P3. Paid orders also require P10.

- **P11.01** Publish menu items and availability — locally verified (`apps/orders` `MenuItem`, `orders` entitlement, `PositiveBigIntegerField` `scope_mask` `2^30..2^33`, dual-channel + public menu read, bilingual `WorkspaceMenu` & `PublicMenuOrder`); see [spec](../specs/064-menu-items-availability/spec.md).
- **P11.02** Submit an order with price snapshots — locally verified (`OrderSequence`, `Order`, `OrderLineItem` immutable integer minor-unit snapshots, mandatory caller-scoped `Idempotency-Key`, SHA-256-only `public_status_token`); see [spec](../specs/065-order-submission-snapshots/spec.md).
- **P11.03** Process and complete orders — locally verified (`submitted -> confirmed -> preparing -> ready -> completed` & pre-completion `cancelled`, O(1) batched `GET /v1/orders`, `ETag`/`If-Match`, bilingual `WorkspaceOrders`); see [spec](../specs/066-order-processing-completion/spec.md).

**Exit check** — Locally verified: end-to-end menu-to-order workflow with duplicate submission protection, immutable price snapshots, concurrent `order_number`/idempotency/`If-Match` safety, and PII-free webhook outbox (`197` PostgreSQL + Redis tests, `20` OpenAPI contract tests, `184` Playwright E2E).

### P12 — Cases and documents

Requires P6 and privacy review for sensitive data.

- **P12.01** Manage cases and parties — locally verified (`apps/legal` `CaseSequence`, `Case`, `CaseParty`, `legal` entitlement, `bigint` scopes `2^34..2^39`, fail-closed `ActorScope`, bilingual `WorkspaceCases`); see [spec](../specs/067-cases-and-parties/spec.md).
- **P12.02** Authorize private document access — locally verified (`CaseDocument`, `CaseDocumentAccess`, hardened `LocalPrivateDocumentStorage`, lock-free `multipart/form-data` upload, fail-closed `restricted` visibility denying API credentials, zero PII/filename/storage_key in events/audit, bilingual `WorkspaceCaseDocuments`); see [spec](../specs/068-private-documents/spec.md).
- **P12.03** Track tasks and deadlines — locally verified (`CaseTask`, URL-safe signed cursor deadline queue, O(1) `select_related("case")`, bilingual `WorkspaceCaseTasks`); see [spec](../specs/069-case-tasks-deadlines/spec.md).

**Exit check** — Locally verified: case-to-party-to-restricted-document-to-task workflow with grant/download/revoke enforcement and minimal PII-free event payloads (`203` PostgreSQL + Redis tests, `21` OpenAPI contract tests, `189` Playwright E2E).

### P13 — Organization scheduling

Requires P6 and P7. Apply privacy review before live use.

- **P13.01** Manage departments and provider assignments — locally verified (`DepartmentProviderAssignment`, fail-closed `ActorScope`, bilingual `WorkspaceProviders`); see [spec](../specs/070-department-provider-assignments/spec.md).
- **P13.02** Authorize cross-workspace free/busy sharing — locally verified (`FreeBusyGrant`, opaque busy intervals, bilingual `WorkspaceFreeBusySharing`); see [spec](../specs/071-cross-workspace-free-busy/spec.md).
- **P13.03** Coordinate rooms, transfers and waitlists — locally verified (atomic room coordination, transfer, waitlist promotion, bilingual `WorkspaceOrgCoordination`); see [spec](../specs/072-rooms-transfers-waitlists/spec.md).

**Exit check** — Locally verified via `apps/booking/tests/test_p13_exit_check.py`, live Nginx staging room/transfer/waitlist browser flow, and the P8–P13 QA remediation gate (`QA_REMEDIATION_P8_P13_REPORT.md`).

## Developer contract coverage

These are proposed contract families governed by the [contract conventions](contract-conventions.md). Finalize precise fields, scopes, errors and event versions in each feature spec. Add operations and events for every supported business transition.

| Capability | External operations under /v1 | Representative outbound events |
| --- | --- | --- |
| Workspace and team | Read settings, update allowed fields, manage authorized memberships | workspace.updated, membership.revoked |
| Profile and catalog | Read published profiles, manage services, locations and assignments | profile.published, profile.unpublished, service.updated, provider.assigned |
| Customers | Search, create and update permitted contacts | customer.created, customer.updated |
| Scheduling | Manage schedules and exceptions, query availability | schedule.updated, schedule_exception.created |
| Appointments | Create, retrieve, list, confirm, decline, reschedule, cancel and record outcomes | appointment.created, appointment.confirmed, appointment.declined, appointment.rescheduled, appointment.cancelled, appointment.checked_in, appointment.completed, appointment.no_show |
| Resources and capacity | Query resources, create holds, confirm and release | resource.updated, capacity_booking.held, capacity_booking.expired, occurrence.capacity_changed |
| CRM | Manage leads, deals and follow-ups | lead.created, deal.stage_changed |
| Payments and billing | Create checkout, read payment state, request refunds, retrieve invoices | payment.succeeded, payment.refunded, billing_record.issued |
| Menu and orders | Read menu, submit and track orders | menu.updated, order.completed |
| Cases and organizations | Access permitted case metadata, assignments and authorized availability | case.updated, assignment.changed, waitlist.updated |

## Release checks for every example

- **Business flow** — Map the example to feature IDs. Exercise setup, the primary action, a change and a failure in Arabic and English on desktop and mobile. Verify permissions and plan restrictions.
- **Independent client** — From a clean sandbox, provision scoped access and a receiver. Use published OpenAPI and runnable curl examples to complete the business workflow without the dashboard. Check pagination, request IDs, errors, rate limits, credential revocation, tenant isolation and safe retries. Version breaking changes.
- **Event delivery** — Subscribe only to authorized topics. Validate destination safety, signatures, timestamps and minimal payloads. Persist retryable work atomically with the change, then deliver after commit. Test rollback, backoff, delivery history, replay and secret rotation. Deduplicate by stable event ID and reconcile out-of-order events through the API.
- **Cross-channel test** — Create through the API, see the result in the dashboard, change it there and reconcile the signed event with an API read. Repeat with a public action when supported. For appointments, also race both channels for the same slot.
- **Operations** — Capture regression results, real PostgreSQL concurrency checks, measured performance, monitoring, restore and rollback evidence. Record the authorized deployment and production smoke result. Until then keep the example out of the available catalog. Use Coming Soon and an optional waitlist for planned offerings.

## Source references

The local project references are the blueprint (`Modora_Platform_Blueprint_AR.pdf`, pages 5, 10, 23–26) and the business examples (`BUSINESS_EXAMPLES.md`, sections 7–13). The feature IDs in this roadmap are the tracking keys for this plan.
