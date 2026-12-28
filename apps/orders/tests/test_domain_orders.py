import ast
import pathlib
import unittest
from uuid import uuid4

from apps.orders.domain.errors import (
    InvalidMenuItemTransition,
    InvalidOrdersInput,
    InvalidOrderTransition,
)
from apps.orders.domain.menu_validation import (
    format_etag,
    parse_etag,
    validate_menu_item_create,
    validate_menu_item_patch,
)
from apps.orders.domain.order_pricing import (
    MenuItemPricingSnapshot,
    OrderItemRequest,
    calculate_order_totals,
    format_order_number,
    generate_public_status_token,
    hash_public_status_token,
    validate_cancel_payload,
    validate_private_order_payload,
    validate_public_order_payload,
    verify_public_status_token,
)
from apps.orders.domain.transitions import (
    MENU_ITEM_STATUSES,
    ORDER_STATUSES,
    can_edit_menu_item,
    can_transition_menu_item,
    can_transition_order,
    next_menu_item_status,
    next_order_status,
)


class OrdersDomainBoundaryTests(unittest.TestCase):
    def test_domain_has_zero_framework_or_cross_module_imports(self):
        domain_dir = pathlib.Path(__file__).resolve().parent.parent / "domain"
        forbidden_prefixes = (
            "django",
            "rest_framework",
            "celery",
            "redis",
            "apps.billing",
            "apps.payments",
        )
        for py_file in sorted(domain_dir.glob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        for prefix in forbidden_prefixes:
                            self.assertFalse(
                                alias.name.startswith(prefix),
                                f"{py_file.name} imports forbidden module {alias.name}",
                            )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    for prefix in forbidden_prefixes:
                        self.assertFalse(
                            node.module.startswith(prefix),
                            f"{py_file.name} imports from forbidden module {node.module}",
                        )

    def test_api_has_zero_direct_domain_model_or_infra_imports(self):
        api_dir = pathlib.Path(__file__).resolve().parent.parent / "api"
        forbidden = ("apps.orders.domain", "apps.orders.models", "apps.orders.infrastructure")
        for py_file in sorted(api_dir.glob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    for prefix in forbidden:
                        self.assertFalse(
                            node.module.startswith(prefix),
                            f"{py_file.name} imports forbidden layer {node.module}",
                        )


class OrdersDomainTransitionsTests(unittest.TestCase):
    def test_menu_item_lifecycle_matrix(self):
        self.assertEqual(MENU_ITEM_STATUSES, ("draft", "published", "archived"))
        self.assertTrue(can_edit_menu_item("draft"))
        self.assertTrue(can_edit_menu_item("published"))
        self.assertFalse(can_edit_menu_item("archived"))

        self.assertTrue(can_transition_menu_item("draft", "publish"))
        self.assertEqual(next_menu_item_status("draft", "publish"), ("published", "published_at"))
        self.assertTrue(can_transition_menu_item("published", "unpublish"))
        self.assertEqual(next_menu_item_status("published", "unpublish"), ("draft", None))
        self.assertTrue(can_transition_menu_item("draft", "archive"))
        self.assertTrue(can_transition_menu_item("published", "archive"))
        self.assertEqual(next_menu_item_status("published", "archive"), ("archived", "archived_at"))

        for bad_status, bad_action in (
            ("published", "publish"),
            ("draft", "unpublish"),
            ("archived", "publish"),
            ("archived", "unpublish"),
            ("archived", "archive"),
        ):
            self.assertFalse(can_transition_menu_item(bad_status, bad_action))
            with self.assertRaises(InvalidMenuItemTransition):
                next_menu_item_status(bad_status, bad_action)

    def test_order_lifecycle_matrix(self):
        self.assertEqual(
            ORDER_STATUSES,
            ("submitted", "confirmed", "preparing", "ready", "completed", "cancelled"),
        )
        happy_path = [
            ("submitted", "confirm", "confirmed", "confirmed_at", "order.confirmed"),
            ("confirmed", "prepare", "preparing", "preparing_at", "order.preparing"),
            ("preparing", "ready", "ready", "ready_at", "order.ready"),
            ("ready", "complete", "completed", "completed_at", "order.completed"),
        ]
        for start, action, target, ts_field, event_type in happy_path:
            self.assertTrue(can_transition_order(start, action))
            self.assertEqual(next_order_status(start, action), (target, ts_field, event_type))

        for cancellable in ("submitted", "confirmed", "preparing", "ready"):
            self.assertTrue(can_transition_order(cancellable, "cancel"))
            self.assertEqual(
                next_order_status(cancellable, "cancel"),
                ("cancelled", "cancelled_at", "order.cancelled"),
            )

        for terminal in ("completed", "cancelled"):
            for action in ("confirm", "prepare", "ready", "complete", "cancel"):
                self.assertFalse(can_transition_order(terminal, action))
                with self.assertRaises(InvalidOrderTransition):
                    next_order_status(terminal, action)

        # Skipping states is forbidden.
        for start, action in (
            ("submitted", "prepare"),
            ("submitted", "ready"),
            ("submitted", "complete"),
            ("confirmed", "ready"),
            ("confirmed", "complete"),
            ("preparing", "complete"),
            ("ready", "confirm"),
        ):
            with self.assertRaises(InvalidOrderTransition):
                next_order_status(start, action)


class OrdersDomainValidationAndPricingTests(unittest.TestCase):
    def test_etag_round_trip(self):
        self.assertEqual(format_etag(1), '"1"')
        self.assertEqual(parse_etag('"12"'), 12)
        for bad in (None, "", "1", '"0"', '"-1"', '"abc"', 'W/"1"'):
            with self.assertRaises(InvalidOrdersInput):
                parse_etag(bad)

    def test_menu_item_validation(self):
        parsed = validate_menu_item_create(
            {
                "name_en": "  Flat White  ",
                "name_ar": "فلات وايت",
                "price_minor": 6500,
                "currency": "egp",
                "display_order": 2,
            }
        )
        self.assertEqual(parsed["name_en"], "Flat White")
        self.assertEqual(parsed["currency"], "EGP")
        self.assertTrue(parsed["is_available"])
        self.assertEqual(parsed["price_minor"], 6500)

        for bad_payload in (
            {"name_en": "Coffee", "name_ar": "قهوة", "price_minor": -1, "currency": "EGP"},
            {"name_en": "Coffee", "name_ar": "قهوة", "price_minor": True, "currency": "EGP"},
            {"name_en": "Coffee", "name_ar": "قهوة", "price_minor": 100.5, "currency": "EGP"},
            {"name_en": "Coffee", "name_ar": "قهوة", "price_minor": 100, "currency": "EG"},
            {
                "name_en": "Coffee",
                "name_ar": "قهوة",
                "price_minor": 100,
                "currency": "EGP",
                "extra": 1,
            },
            {
                "name_en": "Coffee",
                "name_ar": "قهوة",
                "price_minor": 100,
                "currency": "EGP",
                "department_id": str(uuid4()),
            },
        ):
            with self.assertRaises(InvalidOrdersInput):
                validate_menu_item_create(bad_payload)

        with self.assertRaises(InvalidOrdersInput):
            validate_menu_item_patch({})
        self.assertEqual(validate_menu_item_patch({"is_available": False}), {"is_available": False})

    def test_exact_integer_pricing_and_snapshots(self):
        id_a, id_b = uuid4(), uuid4()
        requests = (
            OrderItemRequest(menu_item_id=id_a, quantity=3, sort_order=0),
            OrderItemRequest(menu_item_id=id_b, quantity=2, sort_order=1),
        )
        snapshots = {
            id_a: MenuItemPricingSnapshot(id_a, "Latte", "لاتيه", 5525, "EGP"),
            id_b: MenuItemPricingSnapshot(id_b, "Croissant", "كرواسون", 4050, "EGP"),
        }
        totals = calculate_order_totals(requests, snapshots, "EGP")
        self.assertEqual(totals.subtotal_minor, 3 * 5525 + 2 * 4050)
        self.assertEqual(totals.total_minor, totals.subtotal_minor)
        self.assertEqual(type(totals.total_minor), int)
        self.assertEqual(totals.item_count, 5)
        self.assertEqual(totals.line_items[0].line_total_minor, 16575)
        self.assertEqual(totals.line_items[1].line_total_minor, 8100)

        # Currency mismatch fails closed.
        bad_snapshots = {
            id_a: MenuItemPricingSnapshot(id_a, "Latte", "لاتيه", 5525, "USD"),
            id_b: MenuItemPricingSnapshot(id_b, "Croissant", "كرواسون", 4050, "EGP"),
        }
        with self.assertRaises(InvalidOrdersInput):
            calculate_order_totals(requests, bad_snapshots, "EGP")

    def test_order_payload_validation_and_token_hashing(self):
        item_id = str(uuid4())
        # Reject duplicate menu_item_id.
        with self.assertRaises(InvalidOrdersInput):
            validate_private_order_payload(
                {
                    "items": [
                        {"menu_item_id": item_id, "quantity": 1},
                        {"menu_item_id": item_id, "quantity": 2},
                    ]
                }
            )
        # Reject client-supplied prices.
        with self.assertRaises(InvalidOrdersInput):
            validate_private_order_payload(
                {"items": [{"menu_item_id": item_id, "quantity": 1, "unit_price_minor": 1}]}
            )
        # Reject public order without phone or email.
        with self.assertRaises(InvalidOrdersInput):
            validate_public_order_payload(
                {"items": [{"menu_item_id": item_id, "quantity": 1}], "guest_name": "Sara"}
            )
        public_parsed = validate_public_order_payload(
            {
                "items": [{"menu_item_id": item_id, "quantity": 2}],
                "guest_name": "Sara",
                "guest_email": "SARA@EXAMPLE.COM",
            }
        )
        self.assertEqual(public_parsed["guest_email"], "sara@example.com")
        self.assertEqual(validate_cancel_payload({"reason": "Changed mind"}), "Changed mind")
        self.assertEqual(format_order_number(2026, 7), "ORD-2026-000007")

        token = generate_public_status_token()
        digest = hash_public_status_token(token)
        self.assertEqual(len(digest), 64)
        self.assertNotEqual(token, digest)
        self.assertTrue(verify_public_status_token(token, digest))
        self.assertFalse(verify_public_status_token("wrong-token", digest))
        self.assertFalse(verify_public_status_token(None, digest))
        self.assertFalse(verify_public_status_token(token, None))
