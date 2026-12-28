from datetime import UTC, datetime

import pytest

from apps.crm.domain.follow_ups import LocalTimeError, is_overdue, resolve_due_time


def test_dst_gap_and_overlap():
    with pytest.raises(LocalTimeError, match="nonexistent_local_time"):
        resolve_due_time("2024-03-10T02:30", "America/New_York", "America/New_York")
    with pytest.raises(LocalTimeError, match="ambiguous_local_time") as error:
        resolve_due_time("2024-11-03T01:30", "America/New_York", "America/New_York")
    assert error.value.offsets == (-300, -240)
    assert resolve_due_time(
        "2024-11-03T01:30", "America/New_York", "America/New_York", -300
    ) == datetime(2024, 11, 3, 6, 30, tzinfo=UTC)
    with pytest.raises(LocalTimeError, match="utc_offset_minutes"):
        resolve_due_time("2024-01-01T09:00", "America/New_York", "America/New_York", 0)


def test_overdue_boundary_and_zone_change():
    now = datetime(2024, 1, 1, tzinfo=UTC)
    assert is_overdue("open", now, now)
    assert not is_overdue("completed", now, now)
    with pytest.raises(LocalTimeError, match="workspace_time_zone_changed"):
        resolve_due_time("2024-01-01T09:00", "UTC", "Africa/Cairo")


def test_title_and_terminal_rules():
    from apps.crm.domain.follow_ups import normalize_title, transition

    assert normalize_title("  Cafe\u0301  ") == "Café"
    for title in ("", "bad\nline", "mdc_" + "a" * 43, "token=private"):
        with pytest.raises(ValueError):
            normalize_title(title)
    assert transition("open", "completed") == "completed"
    with pytest.raises(ValueError, match="follow_up_terminal"):
        transition("cancelled", "completed")
