"""Pure domain logic for multi-location schedule coordination and opaque conflict intervals."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MAX_COORDINATION_DAYS = 7


def validate_coordination_range(start_date: date, end_date: date) -> tuple[date, date]:
    if not (2 <= start_date.year <= 9998 and 2 <= end_date.year <= 9998):
        raise ValueError("date_range")
    if end_date < start_date:
        raise ValueError("date_range")
    if (end_date - start_date).days >= MAX_COORDINATION_DAYS:
        raise ValueError("date_range")
    return start_date, end_date


def merge_half_open_intervals(
    intervals: Iterable[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    cleaned = sorted(
        ((s.astimezone(UTC), e.astimezone(UTC)) for s, e in intervals if s < e),
        key=lambda pair: (pair[0], pair[1]),
    )
    if not cleaned:
        return []
    merged: list[tuple[datetime, datetime]] = [cleaned[0]]
    for start, end in cleaned[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def local_day_utc_windows(
    local_date: date, effective_hours: list[dict], time_zone: str
) -> list[tuple[datetime, datetime]]:
    zone = ZoneInfo(time_zone)
    windows: list[tuple[datetime, datetime]] = []
    for item in effective_hours or ():
        if "start_minute" in item and "end_minute" in item:
            s_min = int(item["start_minute"])
            e_min = int(item["end_minute"])
            start_dt = datetime.combine(local_date, time(s_min // 60, s_min % 60), tzinfo=zone)
            if e_min >= 1440:
                end_dt = datetime.combine(local_date + timedelta(days=1), time(0, 0), tzinfo=zone)
            else:
                end_dt = datetime.combine(local_date, time(e_min // 60, e_min % 60), tzinfo=zone)
            if start_dt < end_dt:
                windows.append((start_dt.astimezone(UTC), end_dt.astimezone(UTC)))
            continue
        raw_start = item.get("start")
        raw_end = item.get("end")
        if not raw_start or not raw_end:
            continue
        start_h, start_m = (int(part) for part in raw_start.split(":", 1))
        if raw_end == "24:00":
            end_dt = datetime.combine(local_date + timedelta(days=1), time(0, 0), tzinfo=zone)
        else:
            end_h, end_m = (int(part) for part in raw_end.split(":", 1))
            end_dt = datetime.combine(local_date, time(end_h, end_m), tzinfo=zone)
        start_dt = datetime.combine(local_date, time(start_h, start_m), tzinfo=zone)
        if start_dt < end_dt:
            windows.append((start_dt.astimezone(UTC), end_dt.astimezone(UTC)))
    return windows


def intervals_overlap(
    a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime
) -> bool:
    return a_start < b_end and b_start < a_end


def day_has_conflict(
    day_windows: list[tuple[datetime, datetime]],
    external_intervals: list[tuple[datetime, datetime]],
) -> bool:
    if not day_windows or not external_intervals:
        return False
    for w_start, w_end in day_windows:
        for e_start, e_end in external_intervals:
            if intervals_overlap(w_start, w_end, e_start, e_end):
                return True
    return False
