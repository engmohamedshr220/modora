from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from apps.booking.domain.policies import buffered_bounds

MAX_OCCUPIED_SPAN = timedelta(hours=72)
_MINUTE = timedelta(minutes=1)
_SLOT_STEP = 15
_MINUTES_PER_DAY = 24 * 60


@dataclass(frozen=True)
class CandidateSlot:
    start: datetime
    end: datetime
    occupied_start: datetime
    occupied_end: datetime


def slot_on_local_grid(starts_at, zone):
    local = starts_at.astimezone(zone)
    return not (local.minute % _SLOT_STEP or local.second or local.microsecond)


def candidate_slot(start, duration_minutes, before_minutes, after_minutes):
    end = start + timedelta(minutes=duration_minutes)
    return CandidateSlot(start, end, *buffered_bounds(start, end, before_minutes, after_minutes))


def candidate_slots(local_date, zone, duration_minutes, before_minutes, after_minutes, now):
    """Generate distinct future quarters in the requested civil day."""
    midnight = datetime.combine(local_date, time.min)
    starts = set()
    for minute in range(0, _MINUTES_PER_DAY, _SLOT_STEP):
        wall_time = midnight + timedelta(minutes=minute)
        for fold in (0, 1):
            start = wall_time.replace(tzinfo=zone, fold=fold).astimezone(UTC)
            if start > now and start.astimezone(zone).replace(tzinfo=None) == wall_time:
                starts.add(start)
    return tuple(
        candidate_slot(start, duration_minutes, before_minutes, after_minutes)
        for start in sorted(starts)
    )


def _working_windows(start, end, zone, days):
    """Project local minute ranges to contiguous windows of elapsed time."""
    window_start = None
    instant = start
    while instant < end:
        local = instant.astimezone(zone)
        minute = local.hour * 60 + local.minute
        is_working = any(
            item["start_minute"] <= minute < item["end_minute"]
            for item in days.get(local.date(), ())
        )
        if is_working and window_start is None:
            window_start = instant
        elif not is_working and window_start is not None:
            yield window_start, instant
            window_start = None
        instant += _MINUTE
    if window_start is not None:
        yield window_start, end


def available_slots(candidates, zone, working_days, occupied_intervals):
    """Yield slots that fit work and avoid start-ordered occupied intervals."""
    if not candidates:
        return
    windows = _working_windows(
        candidates[0].occupied_start, candidates[-1].occupied_end, zone, working_days
    )
    occupied_intervals = iter(occupied_intervals)
    working = next(windows, None)
    occupied = None
    for slot in candidates:
        while working is not None and working[1] <= slot.occupied_start:
            working = next(windows, None)
        if working is None:
            break
        if slot.occupied_start < working[0] or slot.occupied_end > working[1]:
            continue
        if occupied is None or occupied[1] <= slot.occupied_start:
            occupied = next(
                (interval for interval in occupied_intervals if interval[1] > slot.occupied_start),
                None,
            )
        if occupied is None or slot.occupied_end <= occupied[0]:
            yield slot
