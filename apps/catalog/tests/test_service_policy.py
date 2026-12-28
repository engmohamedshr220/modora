import unittest
from decimal import Decimal

from apps.catalog.domain.services import (
    validate_booking_model,
    validate_currency,
    validate_duration_minutes,
    validate_price_amount,
    validate_service_create,
    validate_service_patch,
)
from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES
from apps.workspaces.domain.permissions import READ_SERVICES, WRITE_SERVICES, roles_granting


class ServicePolicyTests(unittest.TestCase):
    def test_booking_model_duration_price_and_currency(self):
        self.assertEqual(validate_booking_model("appointment"), "appointment")
        self.assertEqual(validate_booking_model("capacity"), "capacity")
        for bad in (None, "", "group", "APPOINTMENT"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_booking_model(bad)

        self.assertEqual(validate_duration_minutes(5), 5)
        self.assertEqual(validate_duration_minutes(1440), 1440)
        for bad in (None, True, False, 4, 1441, "30", 30.5):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_duration_minutes(bad)

        self.assertIsNone(validate_price_amount(None))
        self.assertEqual(validate_price_amount("0"), Decimal("0.00"))
        self.assertEqual(validate_price_amount("300.5"), Decimal("300.50"))
        for bad in (True, 100, 100.5, "", " 10", "-1.00", "10.123", "abc"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_price_amount(bad)

        self.assertEqual(validate_currency("EGP"), "EGP")
        self.assertEqual(validate_currency("SAR"), "SAR")
        for bad in (None, "", "egp", "US", "USDD", "123"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_currency(bad)

    def test_create_and_patch_validation(self):
        _, errors = validate_service_create({})
        self.assertEqual(
            errors,
            [("name", "required"), ("duration_minutes", "required"), ("currency", "required")],
        )

        normalized, errors = validate_service_create(
            {
                "name": {"en": "Consultation", "ar": "استشارة"},
                "duration_minutes": 30,
                "price_amount": "300.00",
                "currency": "EGP",
                "booking_model": "appointment",
            }
        )
        self.assertEqual(errors, [])
        self.assertEqual(normalized["price_amount"], Decimal("300.00"))

        _, errors = validate_service_patch({})
        self.assertEqual(errors, [("body", "invalid")])

        normalized_patch, errors = validate_service_patch(
            {"price_amount": None, "is_active": False}
        )
        self.assertEqual(errors, [])
        self.assertIsNone(normalized_patch["price_amount"])
        self.assertFalse(normalized_patch["is_active"])

    def test_shared_registries(self):
        self.assertEqual(
            roles_granting(READ_SERVICES), frozenset({"owner", "receptionist", "provider"})
        )
        self.assertEqual(roles_granting(WRITE_SERVICES), frozenset({"owner"}))
        self.assertIn("service.created", ALLOWED_EVENT_TYPES)
        self.assertIn("service.updated", ALLOWED_EVENT_TYPES)
