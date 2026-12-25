# Appointment notifications tasks (P4.13)

Execute tasks strictly in dependency order after P4.12 is in place. Preserve Modora's DDD layer boundaries (`domain/` pure Python, `application/` use cases & transactions, `infrastructure/` SMTP/broker adapters, `api/` transport only, `tasks.py` delegation, `bootstrap.py` wiring). Never hold database locks during SMTP I/O.

## Phase 1 — Pure domain templates/retry policy and persistence

- [ ] **T001 [P]** Implement pure domain notification rules and bilingual templates in `apps/booking/domain/notifications.py`:
  - Define `NOTIFICATION_KINDS = ("created_confirmed", "created_requested", "confirmed", "declined", "rescheduled", "cancelled")`, `NOTIFICATION_STATUSES = ("pending", "sending", "sent", "exhausted")`, `MAX_NOTIFICATION_ATTEMPTS = 5`, `NOTIFICATION_BACKOFF_SECONDS = (60, 300, 1800, 7200)`, `STALE_SENDING_SECONDS = 120`.
  - Implement `next_retry_at(attempt_count: int, now: datetime) -> datetime | None` returning `None` when `attempt_count >= MAX_NOTIFICATION_ATTEMPTS` else `now + timedelta(seconds=NOTIFICATION_BACKOFF_SECONDS[min(attempt_count - 1, len(NOTIFICATION_BACKOFF_SECONDS) - 1)])`.
  - Implement `render_appointment_email(kind, locale, *, service_name, provider_name, location_name, local_starts_at, local_ends_at, time_zone, appointment_id, approval_expires_local=None) -> tuple[str, str]` returning clean bilingual EN/AR `(subject, body)` with zero secrets.
  - **Completion check:** `uv run python -c "import apps.booking.domain.notifications"` succeeds with zero Django imports.

- [ ] **T002 [P]** Add `AppointmentNotification` model to `apps/booking/models.py` and generate migration `apps/booking/migrations/0008_appointment_notifications.py` with all check constraints and indexes (`booking_notif_appt_idx`, `booking_notif_due_idx`).
  - **Completion check:** `makemigrations --check --dry-run` passes cleanly against PostgreSQL.

## Phase 2 — Infrastructure adapters, application services, Celery tasks, and lifecycle hooks (depends on T001, T002)

- [ ] **T003** Implement `apps/booking/infrastructure/notifications.py`, `apps/booking/application/notifications.py`, `apps/booking/tasks.py`, `apps/booking/bootstrap.py`, and `modora/settings.py`:
  - In `apps/booking/infrastructure/notifications.py`:
    - `MailDeliveryFailed(Exception)` with `code` (`"smtp_unavailable"` or `"mail_disabled"`).
    - `SmtpAppointmentMailAdapter`: sends UTF-8 plain-text email via Django `send_mail` when `settings.REGISTRATION_MAIL_ENABLED` (or `APPOINTMENT_MAIL_ENABLED`) is enabled; raises `MailDeliveryFailed("mail_disabled")` when disabled and `MailDeliveryFailed("smtp_unavailable")` on `OSError`/`SMTPException`.
    - `CeleryNotificationBroker`: calls `deliver_appointment_notification.delay(notification_id)` catching broker errors gracefully so the row stays `pending` for the periodic sweep.
  - In `apps/booking/application/notifications.py`:
    - `enqueue_appointment_notification(appointment, kind, *, broker=None)`: checks authorized email (`appointment.customer.email` for CRM-linked or `appointment.guest_email` for public guest), resolves locale (`customer.preferred_locale or workspace.default_locale`, fallback `"en"`), inserts `AppointmentNotification(status="pending")` inside the caller's active transaction, and registers `transaction.on_commit(lambda: broker.enqueue(str(row.pk)))`.
    - `NotificationDeliveryService(mail_adapter, clock)`: two-phase lock-free `deliver(notification_id)` (short claim TX -> SMTP outside TX -> short outcome TX) and bounded `sweep(batch_size=100)`.
    - `NotificationHistoryService(authority)`: `list_for_appointment(actor, workspace_id, appointment_id, *, limit=25, cursor=None)` checking `READ_APPOINTMENTS`, `APPOINTMENT_BOOKING`, workspace-scoped appointment existence (`BookingNotFound`), and returning privacy-safe metadata snapshots.
  - Hook `enqueue_appointment_notification` inside the committed transactions of `ReservationService`, `PublicBookingService`, `DecisionService`, `RescheduleService`, `PublicRescheduleService`, `CancellationService`, and `PublicCancellationService`.
  - In `apps/booking/tasks.py`: add `@shared_task(name="booking.deliver_notification", ignore_result=True)` and `@shared_task(name="booking.sweep_notifications", ignore_result=True)`.
  - In `modora/settings.py`: add `"apps.booking.tasks"` to `CELERY_IMPORTS` and `"booking-notification-sweep"` (every `30.0`s) to `CELERY_BEAT_SCHEDULE`.
  - Wire `notification_delivery_service()` and `notification_history_service()` in `apps/booking/bootstrap.py`.
  - **Completion check:** Tasks and services import cleanly with zero circular dependencies.

## Phase 3 — API endpoint, OpenAPI, and staging contract (depends on T003)

- [ ] **T004** Expose `GET /v1/appointments/{id}/notifications` and update OpenAPI & contract tests:
  - In `apps/booking/api/reservation_views.py`: add `@csrf_exempt def appointment_notifications_endpoint(request, appointment_id):` enforcing `GET`, dual-channel `appointments:read`, empty body, `limit`/`cursor` pagination, returning `page_envelope`.
  - In `apps/booking/api/urls.py`: add `path("appointments/<uuid:appointment_id>/notifications", appointment_notifications_endpoint)`.
  - In `modora/api/openapi.py`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py`: add `AppointmentNotification`, `AppointmentNotificationPage`, `GET /v1/appointments/{id}/notifications` (`listAppointmentNotifications`, `69` paths / `91` ops), and assert staging nginx regex matches `/v1/appointments/<uuid>/notifications`.
  - **Completion check:** `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

## Phase 4 — Backend PostgreSQL & delivery tests (depends on T004)

- [ ] **T005** Add comprehensive PostgreSQL tests in `apps/booking/tests/test_notifications.py`:
  - Enqueue + delivery tests for `created_confirmed`, `created_requested`, `confirmed`, `declined`, `rescheduled`, `cancelled` in both `en` and `ar`, asserting recipient authorization (no row created when email absent), zero secrets/codes in rendered email, and `status="sent"` after delivery.
  - Lock-free SMTP verification: assert `connection.in_atomic_block` is `False` inside the mocked mail adapter `send()` call!
  - Retry & exhaustion tests: transient `smtp_unavailable` schedules backoff and marks `exhausted` at `attempt_count == 5`; `sweep()` recovers stale `sending` and due `pending` rows in bounded batches.
  - Rollback safety: failed appointment transaction persists zero `AppointmentNotification` rows.
  - History API tests: `GET /v1/appointments/{id}/notifications` session + Bearer, cursor pagination, cross-tenant `404`, disabled entitlement `403`, missing scope `403`, `Cache-Control: no-store`, and zero recipient email / body leakage.
  - **Completion check:** `bash scripts/verify-backend.sh` passes with all tests green.

## Phase 5 — Bilingual dashboard UI + Playwright E2E (parallelizable after T004 contract is fixed)

- [ ] **T006 [P]** Add bilingual notification status history viewer in `frontend/src/workspaces/appointmentNotificationsApi.ts` and wire into `WorkspaceAppointmentRequests.tsx` / `WorkspaceAppointmentCalendar.tsx`, plus Playwright E2E in `frontend/tests/workspace-appointment-notifications.spec.ts`:
  - Expandable/on-demand per-appointment delivery log showing localized kind, status (`sent`/`pending`/`exhausted`), attempt count, and timestamps (`<bdi dir="ltr">`).
  - E2E tests covering EN sent/pending display, AR RTL 320px display, and authority-loss concealment.
  - **Completion check:** In `frontend/`: `npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes.

## Phase 6 — P4 Exit Check, defensive review, and ledger update (depends on T005, T006)

- [ ] **T007** Run full verification gates (`bash scripts/verify-backend.sh`, `uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`, frontend checks, `python3 scripts/verify-staging-local.py`), complete independent defensive review of P4.08–P4.13, and record verified P4.07–P4.13 evidence in `docs/project-status.md` and `AGENTS.md`.
