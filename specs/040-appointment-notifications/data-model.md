# Appointment notifications data model

## New model: `AppointmentNotification` (`apps/booking/migrations/0008_appointment_notifications.py`)

| Field | Type | Notes |
| --- | --- | --- |
| `id` | `UUIDField` (PK) | Default `uuid4`, `editable=False` |
| `workspace` | `ForeignKey("workspaces.Workspace", on_delete=PROTECT)` | Tenant scope |
| `appointment` | `ForeignKey("booking.Appointment", on_delete=PROTECT)` | Owning appointment in same workspace |
| `kind` | `CharField(max_length=24)` | One of `created_confirmed`, `created_requested`, `confirmed`, `declined`, `rescheduled`, `cancelled` |
| `channel` | `CharField(max_length=16, default="email")` | `"email"` |
| `locale` | `CharField(max_length=8)` | `"ar"` or `"en"` |
| `status` | `CharField(max_length=16)` | `"pending"`, `"sending"`, `"sent"`, `"exhausted"` |
| `attempt_count` | `PositiveSmallIntegerField(default=0)` | Incremented on each claim |
| `next_retry_at` | `DateTimeField(null=True)` | Scheduled next attempt when `status="pending"` |
| `last_attempt_at` | `DateTimeField(null=True)` | Timestamp of latest claim |
| `sent_at` | `DateTimeField(null=True)` | Set when `status="sent"` |
| `last_error_code` | `CharField(max_length=32, null=True)` | Bounded safe code (`smtp_unavailable`, `mail_disabled`, `recipient_missing`) |
| `created_at` | `DateTimeField()` | Enqueue timestamp (UTC) |
| `updated_at` | `DateTimeField()` | Monotonic update timestamp (UTC) |

### Constraints & indexes

- Check constraints:
  - `booking_notif_valid_kind`: `kind__in=(...)`
  - `booking_notif_valid_channel`: `channel__in=("email",)`
  - `booking_notif_valid_locale`: `locale__in=("ar", "en")`
  - `booking_notif_valid_status`: `status__in=("pending", "sending", "sent", "exhausted")`
  - `booking_notif_updated`: `updated_at__gte=F("created_at")`
- Indexes:
  - `models.Index(fields=("workspace", "appointment", "created_at", "id"), name="booking_notif_appt_idx")`
  - `models.Index(fields=("status", "next_retry_at", "id"), name="booking_notif_due_idx")`

### Privacy & recipient resolution rule

`AppointmentNotification` does **NOT** store raw recipient email addresses or rendered message bodies. At delivery time, `NotificationDeliveryService` reads the scoped `Appointment` (and linked `Customer` if any) to resolve the authorized email:
- If `appointment.customer_id is not None`: `appointment.customer.email` (must be same `workspace_id`).
- Else if `appointment.source == "public"`: `appointment.guest_email`.
- If the email is absent at delivery time (e.g., cleared from customer record before delivery), mark `status="exhausted"`, `last_error_code="recipient_missing"`, and send nothing.
