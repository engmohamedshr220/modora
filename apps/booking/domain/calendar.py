from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

MAX_CALENDAR_RANGE = timedelta(days=31)


def validate_calendar_range(
    starts_from: datetime | None, starts_to: datetime | None
) -> tuple[datetime | None, datetime | None]:
    if starts_from is None and starts_to is None:
        return None, None
    if starts_from is None or starts_to is None:
        raise ValueError("starts_range")
    if starts_from.utcoffset() is None or starts_to.utcoffset() is None:
        raise ValueError("starts_range")
    start_utc = starts_from.astimezone(UTC)
    end_utc = starts_to.astimezone(UTC)
    if end_utc <= start_utc or end_utc - start_utc > MAX_CALENDAR_RANGE:
        raise ValueError("starts_range")
    return start_utc, end_utc


def format_local_instant(instant: datetime, time_zone: str) -> str:
    return instant.astimezone(ZoneInfo(time_zone)).isoformat()
