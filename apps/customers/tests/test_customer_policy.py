import unittest

from apps.customers.domain.customers import (
    normalize_email,
    normalize_full_name,
    normalize_phone,
    validate_customer_create,
    validate_customer_patch,
    validate_policy_patch,
)
from apps.integrations.domain.credentials import (
    CATALOG_READ,
    CATALOG_WRITE,
    CUSTOMERS_READ,
    CUSTOMERS_WRITE,
    READ,
    WRITE,
    mask_scopes,
    scope_mask,
)
from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES
from apps.workspaces.domain.permissions import READ_CUSTOMERS, WRITE_CUSTOMERS, roles_granting


class CustomerPolicyTests(unittest.TestCase):
    def test_normalization_rules(self):
        self.assertEqual(normalize_full_name("  Layla Hassan "), "Layla Hassan")
        with self.assertRaises(ValueError):
            normalize_full_name("   ")

        self.assertEqual(normalize_email(None), (None, None))
        self.assertEqual(
            normalize_email("  Layla@Example.COM "), ("Layla@Example.COM", "layla@example.com")
        )
        with self.assertRaises(ValueError):
            normalize_email("not-an-email")

        self.assertEqual(normalize_phone(None), (None, None))
        self.assertEqual(
            normalize_phone(" +20 101-234-5678 "), ("+20 101-234-5678", "+201012345678")
        )
        for bad_phone in ("01012345678", "+01234567", "+12345", "abc"):
            with self.subTest(bad_phone=bad_phone), self.assertRaises(ValueError):
                normalize_phone(bad_phone)

    def test_policy_and_customer_validation(self):
        _, errors = validate_policy_patch(
            {"mode": "reuse_existing", "match_fields": []},
            current_mode="reuse_existing",
            current_match_fields=["email"],
        )
        self.assertEqual(errors, [("match_fields", "required")])

        normalized, errors = validate_policy_patch(
            {"mode": "allow_distinct", "match_fields": [], "allow_guest_booking": True},
            current_mode="reuse_existing",
            current_match_fields=["email", "phone"],
        )
        self.assertEqual(errors, [])
        self.assertTrue(normalized["allow_guest_booking"])

        _, errors = validate_customer_create({})
        self.assertEqual(errors, [("full_name", "required")])

        _, errors = validate_customer_patch({})
        self.assertEqual(errors, [("body", "invalid")])

    def test_shared_registries(self):
        self.assertEqual(
            roles_granting(READ_CUSTOMERS), frozenset({"owner", "receptionist", "provider"})
        )
        self.assertEqual(roles_granting(WRITE_CUSTOMERS), frozenset({"owner", "receptionist"}))
        self.assertEqual(scope_mask([CUSTOMERS_READ]), 16)
        self.assertEqual(scope_mask([CUSTOMERS_WRITE]), 32)
        self.assertEqual(
            mask_scopes(63),
            (CATALOG_READ, CATALOG_WRITE, CUSTOMERS_READ, CUSTOMERS_WRITE, READ, WRITE),
        )
        for ev in ("customer.created", "customer.updated", "customer_policy.updated"):
            self.assertIn(ev, ALLOWED_EVENT_TYPES)
