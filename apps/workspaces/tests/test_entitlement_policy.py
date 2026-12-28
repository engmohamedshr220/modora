import unittest

from apps.workspaces.domain.entitlements import (
    BILLING,
    CAPACITY_BOOKING,
    CRM,
    LEGAL,
    ORDERS,
    PAYMENTS,
    PROFESSIONAL_PROFILE,
    RESOURCE_MANAGEMENT,
    SERVICE_CATALOG,
    exceeds_unit_limit,
    has_valid_unit_limit,
    is_known_module,
    validate_requested_units,
)


class EntitlementPolicyTests(unittest.TestCase):
    def test_modules_and_limits(self):
        for code in (
            PROFESSIONAL_PROFILE,
            SERVICE_CATALOG,
            RESOURCE_MANAGEMENT,
            CAPACITY_BOOKING,
            CRM,
            BILLING,
            PAYMENTS,
            ORDERS,
            LEGAL,
        ):
            self.assertTrue(is_known_module(code))
        for code in ("unknown", "SERVICE_CATALOG", None):
            self.assertFalse(is_known_module(code))
            self.assertFalse(has_valid_unit_limit(code, None))
        self.assertTrue(has_valid_unit_limit(PROFESSIONAL_PROFILE, None))
        self.assertFalse(has_valid_unit_limit(PROFESSIONAL_PROFILE, 0))
        self.assertTrue(has_valid_unit_limit(RESOURCE_MANAGEMENT, None))
        self.assertFalse(has_valid_unit_limit(RESOURCE_MANAGEMENT, 0))
        self.assertTrue(has_valid_unit_limit(CAPACITY_BOOKING, None))
        self.assertFalse(has_valid_unit_limit(CAPACITY_BOOKING, 0))
        self.assertTrue(has_valid_unit_limit(CRM, None))
        self.assertFalse(has_valid_unit_limit(CRM, 0))
        self.assertTrue(has_valid_unit_limit(BILLING, None))
        self.assertFalse(has_valid_unit_limit(BILLING, 0))
        self.assertTrue(has_valid_unit_limit(PAYMENTS, None))
        self.assertFalse(has_valid_unit_limit(PAYMENTS, 0))
        self.assertTrue(has_valid_unit_limit(ORDERS, None))
        self.assertFalse(has_valid_unit_limit(ORDERS, 0))
        self.assertTrue(has_valid_unit_limit(LEGAL, None))
        self.assertFalse(has_valid_unit_limit(LEGAL, 0))
        for limit in (0, 2147483647):
            self.assertTrue(has_valid_unit_limit(SERVICE_CATALOG, limit))
        for limit in (None, -1, 2147483648, True, 1.5, "1"):
            self.assertFalse(has_valid_unit_limit(SERVICE_CATALOG, limit))

    def test_quantities(self):
        validate_requested_units(1)
        for value in (0, -1, True, 1.5, None):
            with self.assertRaises(ValueError):
                validate_requested_units(value)
        self.assertFalse(exceeds_unit_limit(2, 1, 3))
        self.assertTrue(exceeds_unit_limit(2, 2, 3))
        for usage in (-1, True, 1.5, None):
            with self.assertRaises(ValueError):
                exceeds_unit_limit(usage, 1, 3)
