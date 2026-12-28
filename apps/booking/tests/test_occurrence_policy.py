"""Pure domain policy unit tests for Occurrence (P8.01)."""

from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from apps.booking.domain.occurrences import (
    format_etag,
    next_occurrence_status,
    parse_etag,
    resolve_occurrence_scope,
    validate_occurrence_capacity,
    validate_occurrence_code,
    validate_occurrence_create,
    validate_occurrence_patch,
    validate_occurrence_range,
    validate_occurrence_status_filter,
    validate_occurrence_timestamp,
    validate_occurrence_title,
    validate_occurrence_window,
)


class OccurrencePolicyTests(unittest.TestCase):
    def test_etag_round_trip(self):
        self.assertEqual(format_etag(1), '"v1"')
        self.assertEqual(format_etag(42), '"v42"')
        self.assertEqual(parse_etag('"v1"'), 1)
        self.assertEqual(parse_etag('"v12"'), 12)
        self.assertEqual(parse_etag("*"), "*")
        for bad in ("v1", '"v0"', '"v-1"', 'W/"v1"', "", None, 1):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_etag(bad)

    def test_code_validation(self):
        self.assertIsNone(validate_occurrence_code(None))
        self.assertEqual(validate_occurrence_code("  SAFARI-0900  "), "safari-0900")
        self.assertEqual(validate_occurrence_code("a"), "a")
        self.assertEqual(validate_occurrence_code("a" * 32), "a" * 32)
        with self.assertRaises(ValueError):
            validate_occurrence_code(None, nullable=False)
        for bad in ("", "   ", "-start", "_start", "a" * 33, "bad space", "bad!char", 123):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_occurrence_code(bad)

    def test_title_validation(self):
        self.assertEqual(validate_occurrence_title({}), {})
        self.assertEqual(
            validate_occurrence_title({"en": "  Morning Group  ", "ar": "المجموعة الصباحية"}),
            {"en": "Morning Group", "ar": "المجموعة الصباحية"},
        )
        self.assertEqual(validate_occurrence_title({"en": "   "}), {})
        self.assertEqual(validate_occurrence_title({"en": "x" * 120}), {"en": "x" * 120})
        for bad in (
            None,
            "string",
            {"fr": "Bonjour"},
            {"en": "line1\nline2"},
            {"en": "line1\rline2"},
            {"en": "bad\x00char"},
            {"en": "x" * 121},
            {"en": 123},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_occurrence_title(bad)

    def test_capacity_validation(self):
        self.assertEqual(validate_occurrence_capacity(1), 1)
        self.assertEqual(validate_occurrence_capacity(100_000), 100_000)
        for bad in (0, -1, 100_001, True, False, 10.5, "10", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_occurrence_capacity(bad)

    def test_timestamp_and_window_validation(self):
        parsed = validate_occurrence_timestamp("2027-02-10T09:00:00+02:00")
        self.assertEqual(parsed, datetime(2027, 2, 10, 7, 0, 0, tzinfo=UTC))
        parsed_z = validate_occurrence_timestamp("2027-02-10T07:00:00.000Z")
        self.assertEqual(parsed_z, datetime(2027, 2, 10, 7, 0, 0, tzinfo=UTC))
        for bad in (
            "2027-02-10T07:00:00",
            "2027-02-10T07:00:00.500Z",
            "2027-02-10 07:00:00Z",
            "not-a-timestamp",
            None,
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_occurrence_timestamp(bad)

        now = datetime(2027, 1, 10, 12, 0, 0, tzinfo=UTC)
        start = now + timedelta(hours=1)
        validate_occurrence_window(
            start, start + timedelta(minutes=1), now=now, require_future_start=True
        )
        validate_occurrence_window(
            start, start + timedelta(days=30), now=now, require_future_start=True
        )
        with self.assertRaises(ValueError):
            validate_occurrence_window(
                now, now + timedelta(hours=1), now=now, require_future_start=True
            )
        with self.assertRaises(ValueError):
            validate_occurrence_window(start, start + timedelta(seconds=59))
        with self.assertRaises(ValueError):
            validate_occurrence_window(start, start + timedelta(days=30, seconds=1))
        with self.assertRaises(ValueError):
            validate_occurrence_window(start, start)

    def test_range_validation(self):
        self.assertEqual(validate_occurrence_range(None, None), (None, None))
        start, end = validate_occurrence_range("2027-02-01T00:00:00Z", "2027-05-05T00:00:00Z")
        self.assertEqual(end - start, timedelta(days=93))
        for s_from, s_to in (
            ("2027-02-01T00:00:00Z", None),
            (None, "2027-02-02T00:00:00Z"),
            ("2027-02-02T00:00:00Z", "2027-02-02T00:00:00Z"),
            ("2027-02-03T00:00:00Z", "2027-02-02T00:00:00Z"),
            ("2027-02-01T00:00:00Z", "2027-05-05T00:00:01Z"),
        ):
            with self.subTest(s_from=s_from, s_to=s_to), self.assertRaises(ValueError):
                validate_occurrence_range(s_from, s_to)

    def test_create_and_patch_validation(self):
        svc = str(uuid4())
        loc = str(uuid4())
        values, errors = validate_occurrence_create(
            {
                "service_id": svc,
                "location_id": loc,
                "starts_at": "2027-02-10T09:00:00+02:00",
                "total_capacity": 25,
            }
        )
        self.assertEqual(errors, [])
        self.assertIsNone(values["provider_id"])
        self.assertEqual(values["title"], {})
        self.assertIsNone(values["code"])
        self.assertIsNone(values["ends_at"])
        self.assertTrue(values["is_public"])

        _, errors = validate_occurrence_create({})
        self.assertEqual(errors, [("body", "invalid")])
        _, errors = validate_occurrence_create(
            {
                "service_id": svc,
                "location_id": loc,
                "starts_at": "2027-02-10T09:00:00Z",
                "total_capacity": 10,
                "reserved_quantity": 0,
            }
        )
        self.assertEqual(errors, [("body", "invalid")])

        for forbidden_key in ("status", "service_id", "reserved_quantity"):
            _, errors = validate_occurrence_patch({forbidden_key: "x"})
            self.assertEqual(errors, [("body", "invalid")])

        _, errors = validate_occurrence_patch({"ends_at": None})
        self.assertEqual(errors, [("ends_at", "invalid")])

        patch_vals, errors = validate_occurrence_patch(
            {"total_capacity": 40, "provider_id": None, "code": None}
        )
        self.assertEqual(errors, [])
        self.assertEqual(patch_vals["total_capacity"], 40)
        self.assertIsNone(patch_vals["provider_id"])
        self.assertIsNone(patch_vals["code"])

    def test_status_filter_validation(self):
        for status in ("scheduled", "closed", "cancelled"):
            self.assertEqual(validate_occurrence_status_filter(status), status)
        for bad in ("active", "expired", "", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_occurrence_status_filter(bad)

    def test_scope_coherence_truth_table(self):
        b1, b2, d1, d2 = uuid4(), uuid4(), uuid4(), uuid4()

        # Unscoped location allows anything valid
        self.assertEqual(
            resolve_occurrence_scope(
                location_branch_id=None,
                location_department_id=None,
                explicit_branch_present=False,
                explicit_branch_id=None,
                explicit_department_present=False,
                explicit_department_id=None,
            ),
            (None, None),
        )
        self.assertEqual(
            resolve_occurrence_scope(
                location_branch_id=None,
                location_department_id=None,
                explicit_branch_present=True,
                explicit_branch_id=b1,
                explicit_department_present=True,
                explicit_department_id=d1,
            ),
            (b1, d1),
        )
        with self.assertRaises(ValueError) as ctx:
            resolve_occurrence_scope(
                location_branch_id=None,
                location_department_id=None,
                explicit_branch_present=False,
                explicit_branch_id=None,
                explicit_department_present=True,
                explicit_department_id=d1,
            )
        self.assertEqual(str(ctx.exception), "department_id")

        # Branch-scoped location defaults to (b1, None), allows (b1, d1), rejects others
        self.assertEqual(
            resolve_occurrence_scope(
                location_branch_id=b1,
                location_department_id=None,
                explicit_branch_present=False,
                explicit_branch_id=None,
                explicit_department_present=False,
                explicit_department_id=None,
            ),
            (b1, None),
        )
        self.assertEqual(
            resolve_occurrence_scope(
                location_branch_id=b1,
                location_department_id=None,
                explicit_branch_present=False,
                explicit_branch_id=None,
                explicit_department_present=True,
                explicit_department_id=d1,
            ),
            (b1, d1),
        )
        for bad_b in (None, b2):
            with self.assertRaises(ValueError) as ctx:
                resolve_occurrence_scope(
                    location_branch_id=b1,
                    location_department_id=None,
                    explicit_branch_present=True,
                    explicit_branch_id=bad_b,
                    explicit_department_present=False,
                    explicit_department_id=None,
                )
            self.assertEqual(str(ctx.exception), "branch_id")

        # Department-scoped location allows only (b1, d1)
        self.assertEqual(
            resolve_occurrence_scope(
                location_branch_id=b1,
                location_department_id=d1,
                explicit_branch_present=False,
                explicit_branch_id=None,
                explicit_department_present=False,
                explicit_department_id=None,
            ),
            (b1, d1),
        )
        with self.assertRaises(ValueError) as ctx:
            resolve_occurrence_scope(
                location_branch_id=b1,
                location_department_id=d1,
                explicit_branch_present=True,
                explicit_branch_id=b1,
                explicit_department_present=True,
                explicit_department_id=d2,
            )
        self.assertEqual(str(ctx.exception), "department_id")
        with self.assertRaises(ValueError) as ctx:
            resolve_occurrence_scope(
                location_branch_id=b1,
                location_department_id=d1,
                explicit_branch_present=True,
                explicit_branch_id=b2,
                explicit_department_present=False,
                explicit_department_id=None,
            )
        self.assertEqual(str(ctx.exception), "branch_id")

    def test_state_transitions(self):
        self.assertEqual(next_occurrence_status("scheduled", "close"), "closed")
        self.assertEqual(next_occurrence_status("closed", "reopen"), "scheduled")
        self.assertEqual(next_occurrence_status("scheduled", "cancel"), "cancelled")
        self.assertEqual(next_occurrence_status("closed", "cancel"), "cancelled")
        for status, action in (
            ("scheduled", "reopen"),
            ("closed", "close"),
            ("cancelled", "close"),
            ("cancelled", "reopen"),
            ("cancelled", "cancel"),
            ("unknown", "close"),
            ("scheduled", "archive"),
        ):
            with self.subTest(status=status, action=action), self.assertRaises(ValueError):
                next_occurrence_status(status, action)
