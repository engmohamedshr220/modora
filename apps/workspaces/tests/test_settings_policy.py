from unittest import TestCase

from apps.workspaces.domain.settings import CHOICES, validate_settings


class SettingsPolicyTests(TestCase):
    def test_supported_choices_and_omissions(self):
        self.assertEqual(validate_settings({}), [])
        for field, choices in CHOICES.items():
            for value in choices:
                with self.subTest(field=field, value=value):
                    self.assertEqual(validate_settings({field: value}), [])

    def test_invalid_values_are_collected_in_order_without_mutation(self):
        values = {"time_zone": "+02:00", "currency": "egp", "default_locale": " ar"}
        self.assertEqual(
            validate_settings(values),
            [("default_locale", "invalid"), ("currency", "invalid"), ("time_zone", "invalid")],
        )
        self.assertEqual(values["default_locale"], " ar")
        for field, value in (
            ("currency", " EGP"),
            ("time_zone", "etc/utc"),
            ("default_locale", None),
        ):
            self.assertEqual(validate_settings({field: value}), [(field, "invalid")])
