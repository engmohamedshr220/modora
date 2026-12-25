from datetime import datetime, timedelta

NOTIFICATION_KINDS = (
    "created_confirmed",
    "created_requested",
    "confirmed",
    "declined",
    "rescheduled",
    "cancelled",
)
NOTIFICATION_STATUSES = ("pending", "sending", "sent", "exhausted")
MAX_NOTIFICATION_ATTEMPTS = 5
NOTIFICATION_BACKOFF_SECONDS = (60, 300, 1800, 7200)
STALE_SENDING_SECONDS = 120

_SUBJECTS = {
    "en": {
        "created_confirmed": "Appointment confirmed",
        "created_requested": "Appointment request received",
        "confirmed": "Appointment confirmed",
        "declined": "Appointment request declined",
        "rescheduled": "Appointment rescheduled",
        "cancelled": "Appointment cancelled",
    },
    "ar": {
        "created_confirmed": "تم تأكيد الموعد",
        "created_requested": "تم استلام طلب الموعد",
        "confirmed": "تم تأكيد الموعد",
        "declined": "تم رفض طلب الموعد",
        "rescheduled": "تمت إعادة جدولة الموعد",
        "cancelled": "تم إلغاء الموعد",
    },
}


def next_retry_at(attempt_count: int, now: datetime) -> datetime | None:
    if attempt_count >= MAX_NOTIFICATION_ATTEMPTS:
        return None
    index = min(max(attempt_count - 1, 0), len(NOTIFICATION_BACKOFF_SECONDS) - 1)
    return now + timedelta(seconds=NOTIFICATION_BACKOFF_SECONDS[index])


def render_appointment_email(
    kind: str,
    locale: str,
    *,
    service_name: str,
    provider_name: str,
    location_name: str,
    local_starts_at: str,
    local_ends_at: str,
    time_zone: str,
    appointment_id: str,
    approval_expires_local: str | None = None,
) -> tuple[str, str]:
    if kind not in NOTIFICATION_KINDS:
        raise ValueError("kind")
    lang = "ar" if locale == "ar" else "en"
    subject = _SUBJECTS[lang][kind]
    if lang == "ar":
        lines = [
            subject,
            f"مرجع الموعد: {appointment_id}",
            f"الخدمة: {service_name}",
            f"مقدم الخدمة: {provider_name}",
            f"الموقع: {location_name}",
            f"البداية: {local_starts_at} ({time_zone})",
            f"النهاية: {local_ends_at} ({time_zone})",
        ]
        if approval_expires_local:
            lines.append(f"موعد انتهاء الموافقة: {approval_expires_local}")
    else:
        lines = [
            subject,
            f"Reference: {appointment_id}",
            f"Service: {service_name}",
            f"Provider: {provider_name}",
            f"Location: {location_name}",
            f"Starts: {local_starts_at} ({time_zone})",
            f"Ends: {local_ends_at} ({time_zone})",
        ]
        if approval_expires_local:
            lines.append(f"Approval expires: {approval_expires_local}")
    return subject, "\n".join(lines)
