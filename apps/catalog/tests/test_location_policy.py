import unittest

from apps.catalog.domain.locations import (
    validate_kind,
    validate_location_create,
    validate_location_patch,
    validate_optional_bilingual,
    validate_time_zone,
)
from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES
from apps.workspaces.domain.permissions import READ_LOCATIONS, WRITE_LOCATIONS, roles_granting


class LocationPolicyTests(unittest.TestCase):
    def test_kind_and_timezone_validation(self):
        self.assertEqual(validate_kind("physical"), "physical")
        self.assertEqual(validate_kind("virtual"), "virtual")
        for bad_kind in (None, "", "hybrid", "PHYSICAL"):
            with self.subTest(bad_kind=bad_kind), self.assertRaises(ValueError):
                validate_kind(bad_kind)

        self.assertEqual(validate_time_zone("Africa/Cairo"), "Africa/Cairo")
        self.assertEqual(validate_time_zone("Asia/Riyadh"), "Asia/Riyadh")
        for bad_tz in (None, "", "Mars/Olympus", "localtime", "x" * 65):
            with self.subTest(bad_tz=bad_tz), self.assertRaises(ValueError):
                validate_time_zone(bad_tz)

    def test_optional_bilingual_clears_to_none(self):
        self.assertIsNone(validate_optional_bilingual(None, max_length=500))
        self.assertIsNone(validate_optional_bilingual({}, max_length=500))
        self.assertIsNone(validate_optional_bilingual({"en": "   "}, max_length=500))
        self.assertEqual(
            validate_optional_bilingual({"en": " 123 Main St "}, max_length=500),
            {"en": "123 Main St"},
        )

    def test_create_and_patch_validation(self):
        _, errors = validate_location_create({})
        self.assertEqual(
            errors, [("name", "required"), ("kind", "required"), ("time_zone", "required")]
        )

        normalized, errors = validate_location_create(
            {
                "name": {"en": "Main Clinic", "ar": "العيادة الرئيسية"},
                "kind": "physical",
                "time_zone": "Africa/Cairo",
                "address": {"en": "Zamalek"},
                "is_active": True,
                "is_public": False,
            }
        )
        self.assertEqual(errors, [])
        self.assertEqual(normalized["kind"], "physical")
        self.assertFalse(normalized["is_public"])

        _, errors = validate_location_patch({})
        self.assertEqual(errors, [("body", "invalid")])

        _, errors = validate_location_patch({"is_active": "yes"})
        self.assertEqual(errors, [("is_active", "invalid")])

        normalized_patch, errors = validate_location_patch({"address": None})
        self.assertEqual(errors, [])
        self.assertEqual(normalized_patch, {"address": None})

    def test_shared_registries(self):
        self.assertEqual(
            roles_granting(READ_LOCATIONS), frozenset({"owner", "receptionist", "provider"})
        )
        self.assertEqual(roles_granting(WRITE_LOCATIONS), frozenset({"owner"}))
        self.assertIn("location.created", ALLOWED_EVENT_TYPES)
        self.assertIn("location.updated", ALLOWED_EVENT_TYPES)
