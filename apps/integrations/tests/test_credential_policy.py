import unittest
from datetime import UTC, datetime, timedelta

from apps.integrations.domain.credentials import (
    BILLING_READ,
    BILLING_WRITE,
    BOOKING_POLICY_READ,
    BOOKING_POLICY_WRITE,
    CAPACITY_READ,
    CAPACITY_WRITE,
    CRM_READ,
    CRM_WRITE,
    DEALS_READ,
    DEALS_WRITE,
    FOLLOW_UPS_COMPLETE,
    FOLLOW_UPS_READ,
    FOLLOW_UPS_WRITE,
    LEGAL_CASES_READ,
    LEGAL_CASES_WRITE,
    LEGAL_DOCUMENTS_READ,
    LEGAL_DOCUMENTS_WRITE,
    LEGAL_TASKS_READ,
    LEGAL_TASKS_WRITE,
    MENU_READ,
    MENU_WRITE,
    ORDERS_READ,
    ORDERS_WRITE,
    PAYMENTS_READ,
    PAYMENTS_REFUND,
    PAYMENTS_WRITE,
    PIPELINE_WRITE,
    READ,
    WORKSPACE_METRICS_READ,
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
            ([CAPACITY_READ], 16384),
            ([CAPACITY_WRITE], 32768),
            ([CAPACITY_READ, CAPACITY_WRITE], 49152),
            ([WORKSPACE_METRICS_READ], 65536),
            ([CRM_READ], 131072),
            ([CRM_WRITE], 262144),
            ([CRM_READ, CRM_WRITE], 393216),
            ([DEALS_READ], 524288),
            ([DEALS_WRITE], 1048576),
            ([PIPELINE_WRITE], 2097152),
            ([FOLLOW_UPS_READ], 4194304),
            ([FOLLOW_UPS_WRITE], 8388608),
            ([FOLLOW_UPS_COMPLETE], 16777216),
            ([BILLING_READ], 33554432),
            ([BILLING_WRITE], 67108864),
            ([PAYMENTS_READ], 134217728),
            ([PAYMENTS_WRITE], 268435456),
            ([PAYMENTS_REFUND], 536870912),
            ([MENU_READ], 1073741824),
            ([MENU_WRITE], 2147483648),
            ([ORDERS_READ], 4294967296),
            ([ORDERS_WRITE], 8589934592),
            ([LEGAL_CASES_READ], 17179869184),
            ([LEGAL_CASES_WRITE], 34359738368),
            ([LEGAL_DOCUMENTS_READ], 68719476736),
            ([LEGAL_DOCUMENTS_WRITE], 137438953472),
            ([LEGAL_TASKS_READ], 274877906944),
            ([LEGAL_TASKS_WRITE], 549755813888),
        ):
            self.assertEqual(scope_mask(scopes), mask)
            self.assertEqual(mask_scopes(mask), tuple(sorted(scopes)))
        self.assertEqual(len(mask_scopes(65535)), 16)
        self.assertEqual(len(mask_scopes(131071)), 17)
        self.assertEqual(mask_scopes(131072), (CRM_READ,))
        self.assertEqual(len(mask_scopes(4194303)), 22)
        self.assertEqual(len(mask_scopes(1073741823)), 30)
        self.assertEqual(len(mask_scopes(17179869183)), 34)
        self.assertEqual(len(mask_scopes(1099511627775)), 40)
        for scopes in (None, [], READ, [READ, READ], [None], [[]], ["other"], [READ, WRITE, READ]):
            with self.subTest(scopes=scopes), self.assertRaises(ValueError):
                scope_mask(scopes)
        with self.assertRaises(ValueError):
            mask_scopes(0)
        with self.assertRaises(ValueError):
            mask_scopes(1099511627776)

    def test_status_boundary_and_precedence(self):
        now = datetime.now(UTC)
        self.assertEqual(credential_status(None, now, now - timedelta(microseconds=1)), "active")
        self.assertEqual(credential_status(None, now, now), "expired")
        self.assertEqual(credential_status(now, now, now), "revoked")
