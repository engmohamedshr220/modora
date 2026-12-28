"""Pure follow-up lifecycle and workspace-local time rules."""

import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apps.crm.domain.deals import normalize_title as _normalize_title

_CREDENTIAL = re.compile(
    r"(?i)\b(?:bearer\s+\S+|(?:api[_-]?key|token|password|secret)\s*[:=]\s*\S+)"
)
_LOCAL_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}")


def normalize_title(value):
    value = _normalize_title(value)
    if _CREDENTIAL.search(value) or re.search(r"mdc_[A-Za-z0-9_-]{43}", value):
        raise ValueError("title")
    return value


class LocalTimeError(ValueError):
    def __init__(self, code, offsets=()):
        self.code = code
        self.offsets = offsets
        super().__init__(code)


def resolve_due_time(local, zone_name, current_zone, offset_minutes=None):
    if not isinstance(zone_name, str) or not zone_name or len(zone_name) > 64:
        raise LocalTimeError("time_zone")
    if zone_name != current_zone:
        raise LocalTimeError("workspace_time_zone_changed")
    if not isinstance(local, str) or not _LOCAL_TIME.fullmatch(local):
        raise LocalTimeError("due_local")
    try:
        zone = ZoneInfo(zone_name)
        wall = datetime.fromisoformat(local)
    except (ValueError, TypeError, ZoneInfoNotFoundError) as exc:
        raise LocalTimeError("due_local") from exc
    if offset_minutes is not None and (
        type(offset_minutes) is not int or abs(offset_minutes) > 1440
    ):
        raise LocalTimeError("utc_offset_minutes")
    candidates = {}
    for fold in (0, 1):
        aware = wall.replace(tzinfo=zone, fold=fold)
        try:
            instant = aware.astimezone(UTC)
            if instant.astimezone(zone).replace(tzinfo=None) == wall:
                offset = int(aware.utcoffset().total_seconds() / 60)
                candidates[offset] = instant
        except OverflowError as exc:
            raise LocalTimeError("due_local") from exc
    if not candidates:
        raise LocalTimeError("nonexistent_local_time")
    if len(candidates) > 1 and offset_minutes is None:
        raise LocalTimeError("ambiguous_local_time", tuple(sorted(candidates)))
    if offset_minutes is not None:
        if offset_minutes not in candidates:
            raise LocalTimeError("utc_offset_minutes")
        return candidates[offset_minutes]
    return next(iter(candidates.values()))


def is_overdue(status, due_at, now):
    return status == "open" and due_at <= now


def transition(status, target):
    if status != "open":
        raise ValueError("follow_up_terminal")
    if target not in {"completed", "cancelled"}:
        raise ValueError("status")
    return target
