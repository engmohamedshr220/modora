# Send authorized transactional appointment confirmations

**Branch** `feat/appointments`  
**Milestone** P4.13  
**Status** Ready for implementation

## User stories

1. When an appointment is created (`confirmed` or `requested`), confirmed, declined, rescheduled, or cancelled, and the appointment has an authorized recipient email within its workspace (either a scoped CRM customer's email or an optional guest fulfillment email), Modora durably enqueues a bilingual transactional email in the same database transaction and delivers it asynchronously after commit.
2. If the database transaction rolls back (for example due to a booking conflict or event failure), no notification record is persisted and no email is sent.
3. Transient SMTP failures are retried with bounded exponential backoff up to a maximum attempt limit without ever holding database locks during SMTP I/O; exhausted notifications are recorded cleanly with a safe error code.
4. Emails are rendered in the recipient's preferred locale (or workspace default locale, Arabic or English) with location-timezone local times and zero secrets (never including guest management codes, digests, session tokens, or other workspaces' data).
5. An authorized workspace operator (session or `appointments:read` Bearer credential) inspects privacy-safe delivery status history for a scoped appointment via `GET /v1/appointments/{id}/notifications` in English or Arabic.

## Requirements

- **FR-001** Persist `AppointmentNotification` outbox rows inside the same database transaction as committed appointment transitions (`created_confirmed`, `created_requested`, `confirmed`, `declined`, `rescheduled`, `cancelled`) ONLY when the appointment has an authorized recipient email (scoped CRM customer email or visitor-supplied guest email). Enqueue the Celery delivery task with only the notification UUID via `transaction.on_commit`.
- **FR-002** Deliver notifications through a two-phase lock-free worker flow: claim with a short atomic `select_for_update(skip_locked=True)` transaction, release all DB locks before calling SMTP (`BookingMailAdapter` with bounded timeout), and record the delivery outcome (`sent`, `pending` with bounded exponential backoff, or `exhausted`) in a second short atomic transaction.
- **FR-003** Provide a periodic Celery Beat sweep (`booking.sweep_notifications`) that processes due `pending` retries and recovers stale `sending` rows in bounded batches (max 100 rows per run).
- **FR-004** Render bilingual AR/EN plain-text transactional templates in pure domain code (`apps/booking/domain/notifications.py`) displaying localized service/provider/location names, location-timezone local start/end times, and approval deadline (for `requested`). Strictly exclude guest management codes, digests, credentials, and cross-tenant data.
- **FR-005** Provide `GET /v1/appointments/{id}/notifications` for session callers (`appointments:read`, `Modora-Workspace`) and Bearer credentials (`appointments:read`), requiring `appointment_booking` entitlement, scoped to the workspace (`404 not_found` for cross-tenant or absent appointment IDs), cursor-paginated, returning only privacy-safe delivery metadata (zero recipient emails, zero email bodies, zero raw SMTP tracebacks).
- **FR-006** Add bilingual EN/AR notification status display in the dashboard appointment UI (`WorkspaceAppointmentRequests` / `WorkspaceAppointmentCalendar`) with Playwright E2E coverage and authority-loss concealment.

## Acceptance criteria

- **SC-001** Committed create, confirm, decline, reschedule, and cancel transitions with an authorized email enqueue one `AppointmentNotification`, deliver a bilingual AR/EN email via the mail adapter without holding DB locks, and mark `status="sent"`. Appointments without an authorized email enqueue zero notifications.
- **SC-002** Automated PostgreSQL tests verify transactional rollback leaves zero notification rows, transient SMTP failure schedules bounded retry and reaches `exhausted` after max attempts, periodic sweep recovers due/stale rows, `GET /v1/appointments/{id}/notifications` enforces tenant isolation (`404`), entitlement (`403`), scope (`403`), cursor pagination, `Cache-Control: no-store`, and excludes emails/codes/bodies.
- **SC-003** OpenAPI contract (`69` paths / `91` operations), staging contract, Ruff, Gitleaks, frontend checks, Playwright E2E, and independent defensive review all pass, completing the P4 Exit Check.
