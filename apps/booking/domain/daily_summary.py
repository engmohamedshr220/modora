from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CHECK_IN_WINDOW = timedelta(minutes=30)
MAX_DAILY_APPOINTMENTS = 50


class InvalidSummaryDate(ValueError):
    """Raised when the requested summary date is invalid."""


def day_range_utc(target_date: date, time_zone: str = "UTC") -> tuple[datetime, datetime]:
    """Convert a calendar date in an IANA timezone to a half-open [start_utc, end_utc) range."""
    try:
        tz = ZoneInfo(time_zone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        tz = UTC
    local_start = datetime.combine(target_date, time.min, tzinfo=tz)
    local_end = datetime.combine(target_date + timedelta(days=1), time.min, tzinfo=tz)
    return local_start.astimezone(UTC), local_end.astimezone(UTC)


@dataclass(frozen=True)
class SummaryCounts:
    requested: int = 0
    confirmed: int = 0
    checked_in: int = 0
    completed: int = 0
    no_show: int = 0
    cancelled: int = 0
    declined: int = 0
    expired: int = 0

    @property
    def total(self) -> int:
        return (
            self.requested
            + self.confirmed
            + self.checked_in
            + self.completed
            + self.no_show
            + self.cancelled
            + self.declined
            + self.expired
        )

    def as_dict(self) -> dict[str, int]:
        return {
            "total": self.total,
            "requested": self.requested,
            "confirmed": self.confirmed,
            "checked_in": self.checked_in,
            "completed": self.completed,
            "no_show": self.no_show,
            "cancelled": self.cancelled,
            "declined": self.declined,
            "expired": self.expired,
        }


@dataclass(frozen=True)
class NextAction:
    kind: str
    count: int
    priority: int

    def as_dict(self) -> dict[str, int | str]:
        return {
            "kind": self.kind,
            "count": self.count,
            "priority": self.priority,
        }


def compute_next_actions(
    *,
    counts: SummaryCounts,
    check_in_due_count: int = 0,
    no_show_candidate_count: int = 0,
    profile_published: bool = True,
    has_availability: bool = True,
) -> tuple[NextAction, ...]:
    """Compute prioritized next-action recommendations for the daily dashboard."""
    actions: list[NextAction] = []
    if counts.requested > 0:
        actions.append(NextAction(kind="confirm_pending", count=counts.requested, priority=1))
    if check_in_due_count > 0:
        actions.append(NextAction(kind="check_in_due", count=check_in_due_count, priority=2))
    if counts.checked_in > 0:
        actions.append(NextAction(kind="complete_checked_in", count=counts.checked_in, priority=3))
    if no_show_candidate_count > 0:
        actions.append(NextAction(kind="mark_no_show", count=no_show_candidate_count, priority=4))
    if not profile_published:
        actions.append(NextAction(kind="publish_profile", count=1, priority=5))
    if not has_availability:
        actions.append(NextAction(kind="add_availability", count=1, priority=6))
    return tuple(sorted(actions, key=lambda item: item.priority))
