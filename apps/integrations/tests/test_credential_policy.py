import unittest
from datetime import UTC, datetime, timedelta

from apps.integrations.domain.credentials import (
    BOOKING_POLICY_READ,
    BOOKING_POLICY_WRITE,
    READ,
    WRITE,
    credential_status,
    mask_scopes,
    normalize_label,
    scope_mask,
)


class CredentialPolicyTests(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(normalize_label(" e\u0301 "), "é")
        self.assertEqual(normalize_label("  تكامل  "), "تكامل")
        self.assertEqual(normalize_label("x" * 80), "x" * 80)
        for value in ("", "x" * 81, None, "a\nb", "\nabc", "abc\t", "a\u202eb", "mdc_" + "a" * 43):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_label(value)

    def test_scopes(self):
        for scopes, mask in (
            ([READ], 1),
            ([WRITE], 2),
            ([WRITE, READ], 3),
            ([BOOKING_POLICY_READ], 64),
            ([BOOKING_POLICY_WRITE, BOOKING_POLICY_READ, READ], 193),
        ):
            self.assertEqual(scope_mask(scopes), mask)
            self.assertEqual(mask_scopes(mask), tuple(sorted(scopes)))
        for scopes in (None, [], READ, [READ, READ], [None], [[]], ["other"], [READ, WRITE, READ]):
            with self.subTest(scopes=scopes), self.assertRaises(ValueError):
                scope_mask(scopes)
        with self.assertRaises(ValueError):
            mask_scopes(0)

    def test_status_boundary_and_precedence(self):
        now = datetime.now(UTC)
        self.assertEqual(credential_status(None, now, now - timedelta(microseconds=1)), "active")
        self.assertEqual(credential_status(None, now, now), "expired")
        self.assertEqual(credential_status(now, now, now), "revoked")
