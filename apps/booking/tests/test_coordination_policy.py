"""Pure domain unit tests for P6.03 multi-location schedule coordination."""

from __future__ import annotations

import ast
import unittest
from datetime import UTC, date, datetime
from pathlib import Path

from apps.booking.domain.coordination import (
    MAX_COORDINATION_DAYS,
    day_has_conflict,
    intervals_overlap,
    local_day_utc_windows,
    merge_half_open_intervals,
    validate_coordination_range,
)


class CoordinationDomainPolicyTests(unittest.TestCase):
    def test_domain_module_has_no_django_imports(self):
        source = Path("apps/booking/domain/coordination.py").read_text()
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith("django"))
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertFalse(node.module.startswith("django"))
                self.assertFalse(node.module.startswith("apps."))

    def test_validate_coordination_range(self):
        self.assertEqual(MAX_COORDINATION_DAYS, 7)
        d1 = date(2027, 1, 10)
        d7 = date(2027, 1, 16)
        d8 = date(2027, 1, 17)
        self.assertEqual(validate_coordination_range(d1, d1), (d1, d1))
        self.assertEqual(validate_coordination_range(d1, d7), (d1, d7))
        for bad_start, bad_end in (
            (d1, d8),
            (d7, d1),
            (date(1, 12, 31), date(2, 1, 1)),
            (date(9998, 12, 31), date(9999, 1, 1)),
        ):
            with self.subTest(bad=(bad_start, bad_end)), self.assertRaises(ValueError):
                validate_coordination_range(bad_start, bad_end)

    def test_merge_half_open_intervals(self):
        t = lambda h, m=0: datetime(2027, 1, 10, h, m, tzinfo=UTC)  # noqa: E731
        self.assertEqual(merge_half_open_intervals([]), [])
        self.assertEqual(
            merge_half_open_intervals([(t(10), t(10))]),
            [],
        )
        merged = merge_half_open_intervals(
            [
                (t(14), t(15)),
                (t(10), t(11)),
                (t(10, 30), t(12)),
                (t(12), t(13)),
            ]
        )
        self.assertEqual(merged, [(t(10), t(13)), (t(14), t(15))])

    def test_local_day_utc_windows_and_conflict(self):
        d = date(2027, 1, 12)
        cairo = local_day_utc_windows(d, [{"start": "09:00", "end": "17:00"}], "Africa/Cairo")
        dubai = local_day_utc_windows(d, [{"start": "09:00", "end": "17:00"}], "Asia/Dubai")
        self.assertEqual(
            cairo,
            [(datetime(2027, 1, 12, 7, 0, tzinfo=UTC), datetime(2027, 1, 12, 15, 0, tzinfo=UTC))],
        )
        self.assertEqual(
            dubai,
            [(datetime(2027, 1, 12, 5, 0, tzinfo=UTC), datetime(2027, 1, 12, 13, 0, tzinfo=UTC))],
        )
        self.assertTrue(intervals_overlap(cairo[0][0], cairo[0][1], dubai[0][0], dubai[0][1]))
        self.assertTrue(
            day_has_conflict(
                cairo,
                [
                    (
                        datetime(2027, 1, 12, 10, 0, tzinfo=UTC),
                        datetime(2027, 1, 12, 10, 30, tzinfo=UTC),
                    )
                ],
            )
        )
        self.assertFalse(
            day_has_conflict(
                cairo,
                [
                    (
                        datetime(2027, 1, 12, 15, 0, tzinfo=UTC),
                        datetime(2027, 1, 12, 16, 0, tzinfo=UTC),
                    )
                ],
            )
        )
        midnight = local_day_utc_windows(d, [{"start": "22:00", "end": "24:00"}], "UTC")
        self.assertEqual(
            midnight,
            [(datetime(2027, 1, 12, 22, 0, tzinfo=UTC), datetime(2027, 1, 13, 0, 0, tzinfo=UTC))],
        )
