import ipaddress
import unicodedata
from urllib.parse import urlsplit

ALLOWED_EVENT_TYPES = (
    "workspace.created",
    "workspace.updated",
    "profile.updated",
    "location.created",
    "location.updated",
    "service.created",
    "service.updated",
    "provider.created",
    "provider.updated",
    "provider.assigned",
    "provider.unassigned",
    "customer.created",
    "customer.updated",
    "customer_policy.updated",
    "onboarding.confirmed",
    "profile.published",
    "profile.unpublished",
    "schedule.updated",
    "schedule_exception.created",
    "schedule_exception.updated",
    "booking_policy.updated",
    "appointment_buffer.updated",
    "appointment.created",
    "appointment.confirmed",
    "appointment.declined",
    "appointment.rescheduled",
    "appointment.cancelled",
    "appointment.checked_in",
    "appointment.completed",
    "appointment.no_show",
    "membership.invited",
    "membership.invitation_revoked",
    "membership.accepted",
    "membership.revoked",
    "membership.scope_updated",
    "branch.created",
    "branch.updated",
    "branch.archived",
    "department.created",
    "department.updated",
    "department.archived",
    "resource.created",
    "resource.updated",
    "resource.activated",
    "resource.deactivated",
    "resource.archived",
    "occurrence.created",
    "occurrence.updated",
    "occurrence.capacity_changed",
    "occurrence.closed",
    "occurrence.reopened",
    "occurrence.cancelled",
    "capacity_booking.held",
    "capacity_booking.confirmed",
    "capacity_booking.cancelled",
    "capacity_booking.expired",
    "deal.created",
    "deal.stage_changed",
    "follow_up.created",
    "follow_up.updated",
    "follow_up.completed",
    "follow_up.cancelled",
    "pipeline.updated",
    "lead.created",
    "lead.updated",
    "billing_record.issued",
    "billing_record.voided",
    "payment.initiated",
    "payment.succeeded",
    "payment.failed",
    "payment.refunded",
    "menu.item_created",
    "menu.item_updated",
    "menu.item_published",
    "menu.item_unpublished",
    "menu.item_archived",
    "order.submitted",
    "order.confirmed",
    "order.preparing",
    "order.ready",
    "order.completed",
    "order.cancelled",
    "case.created",
    "case.updated",
    "case.status_changed",
    "case.archived",
    "case_party.added",
    "case_party.updated",
    "case_party.removed",
    "case_document.uploaded",
    "case_document.updated",
    "case_document.archived",
    "case_document.access_granted",
    "case_document.access_revoked",
    "case_task.created",
    "case_task.updated",
    "case_task.completed",
    "case_task.cancelled",
    "assignment.changed",
    "free_busy_grant.created",
    "free_busy_grant.accepted",
    "free_busy_grant.revoked",
    "appointment.transferred",
    "waitlist.updated",
)
STATUSES = ("active", "disabled")
MAX_LABEL_LENGTH = 80
MAX_URL_LENGTH = 2048
SECRET_PREFIX_LENGTH = 14


def validate_label(raw):
    if not isinstance(raw, str):
        raise ValueError("label")
    normalized = unicodedata.normalize("NFC", raw).strip()
    if not normalized or len(normalized) > MAX_LABEL_LENGTH:
        raise ValueError("label")
    if any(unicodedata.category(ch).startswith("C") for ch in normalized):
        raise ValueError("label")
    return normalized


def validate_event_types(raw):
    if not isinstance(raw, list) or not raw:
        raise ValueError("event_types")
    allowed = set(ALLOWED_EVENT_TYPES)
    seen = set()
    for item in raw:
        if not isinstance(item, str) or item not in allowed or item in seen:
            raise ValueError("event_types")
        seen.add(item)
    return sorted(seen)


def validate_url_syntax(raw, *, allow_loopback_http=False):
    if not isinstance(raw, str):
        raise ValueError("url")
    value = raw.strip()
    if not value or len(value) > MAX_URL_LENGTH:
        raise ValueError("url")
    if any(ch.isspace() or ord(ch) < 32 for ch in value):
        raise ValueError("url")
    parsed = urlsplit(value)
    if parsed.username is not None or parsed.password is not None or parsed.fragment:
        raise ValueError("url")
    if not parsed.hostname:
        raise ValueError("url")
    try:
        port = parsed.port
    except ValueError:
        raise ValueError("url") from None
    if parsed.scheme == "https":
        return value, parsed.hostname, port or 443
    if (
        allow_loopback_http
        and parsed.scheme == "http"
        and parsed.hostname in ("localhost", "127.0.0.1", "::1")
    ):
        return value, parsed.hostname, port or 80
    raise ValueError("url")


def is_forbidden_ip(ip_obj, *, allow_loopback_http=False):
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if allow_loopback_http and ip_obj.is_loopback:
        return False
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def secret_prefix(secret):
    return secret[:SECRET_PREFIX_LENGTH]
