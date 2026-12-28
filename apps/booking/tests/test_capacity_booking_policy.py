"""Pure domain policy unit tests for CapacityBooking holds (P8.02)."""

from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from apps.booking.domain.capacity_bookings import (
    DEFAULT_HOLD_TTL_MINUTES,
    can_cancel_booking,
    can_confirm_hold,
    compute_hold_expiry,
    format_etag,
    is_hold_expired,
    parse_etag,
    validate_capacity_booking_status_filter,
    validate_hold_create,
)


class CapacityBookingPolicyTests(unittest.TestCase):
    def test_format_etag(self):
        self.assertEqual(format_etag(1), '"v1"')
        self.assertEqual(format_etag(7), '"v7"')

    def test_validate_hold_create(self):
        occ_id = str(uuid4())
        cust_id = str(uuid4())
        values, errors = validate_hold_create(
            {"occurrence_id": occ_id, "customer_id": cust_id, "quantity": 3}
        )
        self.assertEqual(errors, [])
        self.assertEqual(values["quantity"], 3)
        self.assertEqual(values["hold_ttl_minutes"], DEFAULT_HOLD_TTL_MINUTES)

        values2, errors2 = validate_hold_create(
            {
                "occurrence_id": occ_id,
                "customer_id": cust_id,
                "quantity": 1,
                "hold_ttl_minutes": 1440,
            }
        )
        self.assertEqual(errors2, [])
        self.assertEqual(values2["hold_ttl_minutes"], 1440)

        for bad_payload in (
            None,
            [],
            {},
            {"occurrence_id": occ_id, "customer_id": cust_id, "quantity": 1, "extra": 1},
            {"occurrence_id": occ_id, "customer_id": cust_id},
            {"occurrence_id": "bad", "customer_id": cust_id, "quantity": 1},
            {"occurrence_id": occ_id, "customer_id": cust_id.upper(), "quantity": 1},
            {"occurrence_id": occ_id, "customer_id": cust_id, "quantity": 0},
            {"occurrence_id": occ_id, "customer_id": cust_id, "quantity": 100_001},
            {"occurrence_id": occ_id, "customer_id": cust_id, "quantity": True},
            {"occurrence_id": occ_id, "customer_id": cust_id, "quantity": "2"},
            {
                "occurrence_id": occ_id,
                "customer_id": cust_id,
                "quantity": 2,
                "hold_ttl_minutes": 0,
            },
            {
                "occurrence_id": occ_id,
                "customer_id": cust_id,
                "quantity": 2,
                "hold_ttl_minutes": 1441,
            },
            {
                "occurrence_id": occ_id,
                "customer_id": cust_id,
                "quantity": 2,
                "hold_ttl_minutes": False,
            },
        ):
            with self.subTest(bad_payload=bad_payload):
                _, errs = validate_hold_create(bad_payload)
                self.assertTrue(errs)

    def test_status_filter(self):
        for status in ("held", "confirmed", "expired", "cancelled"):
            self.assertEqual(validate_capacity_booking_status_filter(status), status)
        for bad in ("scheduled", "pending", "", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_capacity_booking_status_filter(bad)

    def test_compute_hold_expiry_and_clamping(self):
        now = datetime(2027, 2, 10, 7, 0, 0, tzinfo=UTC)
        far_start = now + timedelta(hours=2)
        near_start = now + timedelta(minutes=8)

        self.assertEqual(
            compute_hold_expiry(now, 15, far_start),
            now + timedelta(minutes=15),
        )
        # Clamped to occurrence.starts_at when TTL would exceed start time
        self.assertEqual(
            compute_hold_expiry(now, 15, near_start),
            near_start,
        )
        # Past or current start raises ValueError
        for bad_start in (now, now - timedelta(seconds=1)):
            with self.subTest(bad_start=bad_start), self.assertRaises(ValueError):
                compute_hold_expiry(now, 15, bad_start)
        with self.assertRaises(ValueError):
            compute_hold_expiry(now, 0, far_start)

    def test_lifecycle_predicates_and_parse_etag(self):
        self.assertEqual(parse_etag('"v1"'), 1)
        self.assertEqual(parse_etag("*"), "*")
        for bad in ("v1", '"v0"', '"v-1"', "", None, 1):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_etag(bad)

        now = datetime(2027, 2, 10, 7, 0, 0, tzinfo=UTC)
        future_exp = now + timedelta(minutes=1)
        past_exp = now - timedelta(seconds=1)

        # Boundary: hold_expires_at == now is expired
        self.assertTrue(is_hold_expired("held", now, now))
        self.assertTrue(is_hold_expired("held", past_exp, now))
        self.assertFalse(is_hold_expired("held", future_exp, now))
        self.assertFalse(is_hold_expired("confirmed", past_exp, now))

        self.assertTrue(can_confirm_hold("held", future_exp, now))
        self.assertFalse(can_confirm_hold("held", now, now))
        self.assertFalse(can_confirm_hold("held", past_exp, now))
        self.assertFalse(can_confirm_hold("confirmed", future_exp, now))
        self.assertFalse(can_confirm_hold("cancelled", future_exp, now))
        self.assertFalse(can_confirm_hold("expired", future_exp, now))

        self.assertTrue(can_cancel_booking("held", future_exp, now))
        self.assertTrue(can_cancel_booking("confirmed", None, now))
        self.assertTrue(can_cancel_booking("confirmed", past_exp, now))
        self.assertFalse(can_cancel_booking("held", now, now))
        self.assertFalse(can_cancel_booking("held", past_exp, now))
        self.assertFalse(can_cancel_booking("cancelled", future_exp, now))
        self.assertFalse(can_cancel_booking("expired", future_exp, now))
