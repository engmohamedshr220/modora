import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from apps.booking.domain.resources import (
    MAX_APPOINTMENT_RESOURCES,
    merge_occupied_intervals,
    parse_resource_ids_query,
    validate_resource_id_list,
)


class ResourceReservationPolicyTests(unittest.TestCase):
    def test_validate_resource_id_list(self):
        self.assertEqual(validate_resource_id_list([]), ())

        u1, u2 = uuid4(), uuid4()
        expected = tuple(sorted((u1, u2), key=str))
        self.assertEqual(validate_resource_id_list([str(u2), str(u1)]), expected)

        # Duplicates rejected
        with self.assertRaises(ValueError):
            validate_resource_id_list([str(u1), str(u1)])

        # Over limit rejected
        too_many = [str(uuid4()) for _ in range(MAX_APPOINTMENT_RESOURCES + 1)]
        with self.assertRaises(ValueError):
            validate_resource_id_list(too_many)

        # Wrong types / non-canonical UUID rejected
        for bad in (None, "not-a-list", {}, [123], ["not-a-uuid"], [str(u1).upper()]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_resource_id_list(bad)

    def test_parse_resource_ids_query(self):
        self.assertEqual(parse_resource_ids_query(None), ())

        u1, u2 = uuid4(), uuid4()
        expected = tuple(sorted((u1, u2), key=str))
        self.assertEqual(parse_resource_ids_query(str(u1)), (u1,))
        self.assertEqual(parse_resource_ids_query(f"{u2},{u1}"), expected)

        # Bad query shapes
        for bad in (
            "",
            ",",
            f"{u1},",
            f",{u1}",
            f"{u1},,{u2}",
            f"{u1},{u1}",
            str(u1).upper(),
            "bad-uuid",
            ",".join(str(uuid4()) for _ in range(MAX_APPOINTMENT_RESOURCES + 1)),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_resource_ids_query(bad)

    def test_merge_occupied_intervals(self):
        base = datetime(2027, 1, 10, 9, 0, tzinfo=UTC)

        def iv(a, b):
            return (base + timedelta(minutes=a), base + timedelta(minutes=b))

        # Empty
        self.assertEqual(list(merge_occupied_intervals(iter(()), iter(()))), [])

        # Single stream
        self.assertEqual(
            list(merge_occupied_intervals([iv(0, 30), iv(60, 90)])), [iv(0, 30), iv(60, 90)]
        )

        # Disjoint multi-stream
        self.assertEqual(
            list(merge_occupied_intervals([iv(0, 30)], [iv(60, 90)])),
            [iv(0, 30), iv(60, 90)],
        )

        # Overlapping, adjacent, nested, and identical-start intervals coalesce
        self.assertEqual(
            list(
                merge_occupied_intervals(
                    [iv(0, 30), iv(60, 120)],
                    [iv(15, 45), iv(45, 60), iv(70, 80)],
                    [iv(0, 20), iv(110, 150)],
                )
            ),
            [iv(0, 150)],
        )
