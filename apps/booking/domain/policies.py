from datetime import UTC, timedelta

MAX_BUFFER = 1440
MAX_POLICY_WINDOW = 10080
BUFFER_FIELDS = ("buffer_before_minutes", "buffer_after_minutes")
POLICY_DEFAULTS = {
    "buffer_before_minutes": 0,
    "buffer_after_minutes": 0,
    "public_booking_enabled": False,
    "approval_required": True,
    "approval_timeout_minutes": None,
    "public_change_cutoff_minutes": None,
}


def _bounded(payload, field, low, high):
    value = payload[field]
    if type(value) is not int or not low <= value <= high:
        raise ValueError(field)


def validate_policy(payload):
    if not isinstance(payload, dict) or payload.keys() != POLICY_DEFAULTS.keys():
        raise ValueError("body")
    for field in BUFFER_FIELDS:
        _bounded(payload, field, 0, MAX_BUFFER)
    for field in ("public_booking_enabled", "approval_required"):
        if type(payload[field]) is not bool:
            raise ValueError(field)
    for field, lower, required in (
        (
            "approval_timeout_minutes",
            1,
            payload["public_booking_enabled"] and payload["approval_required"],
        ),
        ("public_change_cutoff_minutes", 0, payload["public_booking_enabled"]),
    ):
        if required or payload[field] is not None:
            _bounded(payload, field, lower, MAX_POLICY_WINDOW)


def validate_buffer_override(payload):
    if not isinstance(payload, dict) or payload.keys() != set(BUFFER_FIELDS):
        raise ValueError("body")
    if all(payload[field] is None for field in BUFFER_FIELDS):
        return
    for field in BUFFER_FIELDS:
        _bounded(payload, field, 0, MAX_BUFFER)


def _utc(instant):
    if instant.utcoffset() is None:
        raise ValueError("time_zone")
    return instant.astimezone(UTC)


def buffered_bounds(start, end, before_minutes, after_minutes):
    start, end = _utc(start), _utc(end)
    if end <= start:
        raise ValueError("end")
    return start - timedelta(minutes=before_minutes), end + timedelta(minutes=after_minutes)


def approval_deadline(created_at, start, timeout_minutes):
    start = _utc(start)
    if timeout_minutes is None:
        return start
    return min(start, _utc(created_at) + timedelta(minutes=timeout_minutes))


def public_change_allowed(now, start, cutoff_minutes):
    if cutoff_minutes is None:
        return False
    now, start = _utc(now), _utc(start)
    return now < start and now <= start - timedelta(minutes=cutoff_minutes)
