import unittest

from apps.workspaces.domain.audit import normalize_changed_fields


class AuditPolicyTests(unittest.TestCase):
    def test_normalizes_allowed_names(self):
        self.assertEqual(normalize_changed_fields(["currency"]), ["currency"])
        self.assertEqual(normalize_changed_fields(["time_zone", "time_zone"]), ["time_zone"])
        self.assertEqual(
            normalize_changed_fields(iter(["time_zone", "currency", "default_locale"])),
            ["currency", "default_locale", "time_zone"],
        )

    def test_rejects_invalid_names(self):
        for fields in ([], ["name"], ["Currency"], [None], [1], [[]], None, "currency"):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                normalize_changed_fields(fields)
