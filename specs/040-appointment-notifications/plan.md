# Appointment notifications implementation plan

Follow the same transactional outbox + Celery + SMTP architecture proven in `apps/identity` and `apps/integrations`. Keep template rendering and retry policy pure in `domain/`, transaction coordination in `application/`, SMTP and Celery dispatch adapters in `infrastructure/`, and thin HTTP/task entry points in `api/` and `tasks.py`.

## Layer boundaries

- **Domain** (`apps/booking/domain/notifications.py`): pure Python constants (`NOTIFICATION_KINDS`, `NOTIFICATION_STATUSES`, `MAX_NOTIFICATION_ATTEMPTS = 5`, `NOTIFICATION_BACKOFF_SECONDS = (60, 300, 1800, 7200)`), `next_retry_at(attempt_count, now)`, and bilingual `render_appointment_email(kind, locale, *, service_name, provider_name, location_name, local_starts_at, local_ends_at, time_zone, appointment_id, approval_expires_local=None) -> tuple[str, str]` (subject, plain-text body). Zero Django/DB/SMTP imports.
- **Persistence** (`apps/booking/models.py`, `apps/booking/migrations/0008_appointment_notifications.py`): add `AppointmentNotification` model with check constraints on `kind`, `channel`, `status`, `attempt_count >= 0`, and composite indexes `(workspace, appointment, created_at, id)` and `(status, next_retry_at, id)`.
- **Application** (`apps/booking/application/notifications.py`):
  - `enqueue_appointment_notification(appointment, kind, locale=None)`: called inside the business transaction of `ReservationService`, `PublicBookingService`, `DecisionService`, `RescheduleService`, `PublicRescheduleService`, `CancellationService`, and `PublicCancellationService`. Checks authorized recipient email (`customer.email` or `appointment.guest_email`), inserts `AppointmentNotification(status="pending")` if present, and registers `transaction.on_commit(lambda: broker.enqueue(str(notification.pk)))`.
  - `NotificationDeliveryService(mail_adapter, clock)`:
    - `deliver(notification_id)`: Phase 1 short atomic claim (`select_for_update(skip_locked=True)`) -> Phase 2 lock-free `mail_adapter.send(...)` -> Phase 3 short atomic outcome update (`sent`, `pending` + backoff, or `exhausted`).
    - `sweep(batch_size=100)`: recovers stale `sending` rows (`last_attempt_at <= now - 120s`) and processes due `pending` rows (`next_retry_at <= now`).
  - `NotificationHistoryService(authority)`: `list_for_appointment(actor, workspace_id, appointment_id, *, limit=25, cursor=None)` returning privacy-safe metadata pages.
- **Infrastructure** (`apps/booking/infrastructure/notifications.py`):
  - `SmtpAppointmentMailAdapter`: sends plain-text UTF-8 email using Django's configured `EMAIL_BACKEND`/`EMAIL_TIMEOUT` when `APPOINTMENT_MAIL_ENABLED` (or `REGISTRATION_MAIL_ENABLED`) is active, translating SMTP/socket exceptions into `MailDeliveryFailed(code)`.
  - `CeleryNotificationBroker`: calls `deliver_appointment_notification.delay(notification_id)` with error suppression on broker outage (leaving the row `pending` for the periodic sweep!).
- **Celery Tasks & Beat** (`apps/booking/tasks.py`, `modora/settings.py`):
  - `booking.deliver_notification(notification_id)` and `booking.sweep_notifications()`.
  - Register `"apps.booking.tasks"` in `CELERY_IMPORTS` and `"booking-notification-sweep"` (every `30.0`s) in `CELERY_BEAT_SCHEDULE`.
- **API & Wiring** (`apps/booking/api/reservation_views.py`, `apps/booking/api/urls.py`, `apps/booking/bootstrap.py`):
  - Add `appointment_notifications_endpoint` (`GET /v1/appointments/{id}/notifications`).
  - Wire `notification_delivery_service()` and `notification_history_service()` in `apps/booking/bootstrap.py`.
- **OpenAPI & Staging** (`modora/api/openapi.py`, `tests/test_openapi_contract.py`, `tests/test_staging_contract.py`): publish `AppointmentNotification`, `AppointmentNotificationPage`, and `GET /v1/appointments/{id}/notifications` (`69` paths / `91` ops). Existing `deploy/staging/nginx.conf` regex `^/v1/(...|appointments)(/|$)` already routes this path behind reviewer basic auth.
- **Frontend** (`frontend/src/workspaces/appointmentNotificationsApi.ts`, `frontend/src/workspaces/WorkspaceAppointmentRequests.tsx`, `frontend/tests/workspace-appointment-notifications.spec.ts`): bilingual EN/AR notification status history viewer per appointment.

[Data model](data-model.md) · [HTTP contract](contracts/appointment-notifications.md) · [Tasks](tasks.md)
