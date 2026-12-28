from unittest import TestCase

from apps.billing.domain.calculations import (
    calculate_line_total,
    calculate_record_totals,
    compute_balance_due,
    format_etag,
    format_invoice_number,
    parse_etag,
    validate_create_payload,
    validate_currency,
    validate_patch_payload,
)
from apps.billing.domain.errors import InvalidBillingInput, InvalidBillingTransition
from apps.billing.domain.models import LineItemInput
from apps.billing.domain.transitions import (
    can_apply_credit_note,
    can_edit_draft,
    can_issue,
    can_void,
    next_status_after_settlement,
)


class BillingDomainCalculationsTests(TestCase):
    def test_line_and_record_totals_exact_minor_units(self):
        self.assertEqual(calculate_line_total(2, 10000), 20000)
        self.assertEqual(calculate_line_total(1, 5000), 5000)
        totals = calculate_record_totals(
            [
                LineItemInput(description="Consultation", quantity=2, unit_amount_minor=10000),
                LineItemInput(description="Lab fee", quantity=1, unit_amount_minor=5000),
            ],
            tax_minor=3500,
            discount_minor=1000,
        )
        self.assertEqual(totals.subtotal_minor, 25000)
        self.assertEqual(totals.tax_minor, 3500)
        self.assertEqual(totals.discount_minor, 1000)
        self.assertEqual(totals.total_minor, 27500)
        self.assertEqual(totals.line_items[0].line_total_minor, 20000)
        self.assertEqual(totals.line_items[1].sort_order, 1)
        self.assertEqual(compute_balance_due(27500, 10000), 17500)
        self.assertEqual(compute_balance_due(27500, 30000), 0)

    def test_rejects_floats_bools_and_negative_values(self):
        for bad_qty in (0, -1, 1.5, True, "2"):
            with self.assertRaises(InvalidBillingInput):
                calculate_line_total(bad_qty, 100)
        for bad_price in (-1, 10.5, False, "100"):
            with self.assertRaises(InvalidBillingInput):
                calculate_line_total(1, bad_price)
        with self.assertRaises(InvalidBillingInput):
            calculate_record_totals(
                [LineItemInput(description="Item", quantity=1, unit_amount_minor=500)],
                tax_minor=0,
                discount_minor=600,
            )

    def test_currency_validation_iso_4217(self):
        for code in ("EGP", "SAR", "AED", "USD", "EUR", "GBP"):
            self.assertEqual(validate_currency(code), code)
        for bad in ("egp", "XYZ", "US", "USDD", "123", None, ""):
            with self.assertRaises(InvalidBillingInput):
                validate_currency(bad)

    def test_invoice_number_formatting(self):
        self.assertEqual(format_invoice_number("invoice", 2026, 1), "INV-2026-000001")
        self.assertEqual(format_invoice_number("receipt", 2026, 42), "REC-2026-000042")
        self.assertEqual(format_invoice_number("due", 2027, 999), "DUE-2027-000999")
        self.assertEqual(format_invoice_number("credit_note", 2026, 1000000), "CRD-2026-1000000")
        with self.assertRaises(InvalidBillingInput):
            format_invoice_number("unknown", 2026, 1)
        with self.assertRaises(InvalidBillingInput):
            format_invoice_number("invoice", 2026, 0)

    def test_payload_validation_and_etag(self):
        parsed = validate_create_payload(
            {
                "record_type": "invoice",
                "currency": "EGP",
                "title_en": "Clinic Visit",
                "title_ar": "زيارة عيادة",
                "tax_minor": 3500,
                "discount_minor": 1000,
                "line_items": [
                    {
                        "description": "Consultation",
                        "description_ar": "استشارة",
                        "quantity": 2,
                        "unit_amount_minor": 10000,
                    },
                    {"description": "Lab fee", "quantity": 1, "unit_amount_minor": 5000},
                ],
            }
        )
        self.assertEqual(parsed["totals"].total_minor, 27500)
        self.assertEqual(parsed["title_ar"], "زيارة عيادة")
        with self.assertRaises(InvalidBillingInput):
            validate_patch_payload({"currency": "USD"})
        with self.assertRaises(InvalidBillingInput):
            validate_create_payload(
                {
                    "record_type": "invoice",
                    "currency": "EGP",
                    "department_id": "00000000-0000-0000-0000-000000000001",
                    "line_items": [{"description": "Fee", "quantity": 1, "unit_amount_minor": 100}],
                }
            )
        self.assertEqual(format_etag(3), '"3"')
        self.assertEqual(parse_etag('"3"'), 3)
        with self.assertRaises(InvalidBillingInput):
            parse_etag('"0"')
        with self.assertRaises(InvalidBillingInput):
            parse_etag("3")


class BillingDomainTransitionsTests(TestCase):
    def test_state_guards(self):
        self.assertTrue(can_edit_draft("draft"))
        self.assertFalse(can_edit_draft("issued"))
        self.assertTrue(can_issue("draft", 100, 1))
        self.assertFalse(can_issue("draft", 0, 1))
        self.assertFalse(can_issue("draft", 100, 0))
        self.assertFalse(can_issue("issued", 100, 1))

        self.assertTrue(can_void("draft", 0))
        self.assertTrue(can_void("issued", 0))
        self.assertFalse(can_void("issued", 100))
        self.assertFalse(can_void("partially_paid", 100))
        self.assertFalse(can_void("paid", 100))
        self.assertFalse(can_void("void", 0))

        self.assertTrue(can_apply_credit_note("issued"))
        self.assertTrue(can_apply_credit_note("partially_paid"))
        self.assertTrue(can_apply_credit_note("paid"))
        self.assertFalse(can_apply_credit_note("draft"))
        self.assertFalse(can_apply_credit_note("void"))

    def test_settlement_transitions(self):
        self.assertEqual(next_status_after_settlement("issued", 1000, 400), "partially_paid")
        self.assertEqual(next_status_after_settlement("partially_paid", 1000, 1000), "paid")
        self.assertEqual(next_status_after_settlement("issued", 1000, 1000), "paid")
        with self.assertRaises(InvalidBillingTransition):
            next_status_after_settlement("draft", 1000, 500)
        with self.assertRaises(InvalidBillingTransition):
            next_status_after_settlement("void", 1000, 500)
        with self.assertRaises(InvalidBillingTransition):
            next_status_after_settlement("paid", 1000, 1000)
        with self.assertRaises(InvalidBillingTransition):
            next_status_after_settlement("issued", 1000, 1200)
