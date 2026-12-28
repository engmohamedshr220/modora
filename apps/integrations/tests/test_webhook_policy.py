import ipaddress
import socket

from cryptography.fernet import Fernet
from django.test import SimpleTestCase

from apps.integrations.application.webhook_types import WebhookInvalid, WebhookUnavailable
from apps.integrations.domain.webhooks import (
    is_forbidden_ip,
    secret_prefix,
    validate_event_types,
    validate_label,
    validate_url_syntax,
)
from apps.integrations.infrastructure.webhooks import (
    DestinationUrlValidator,
    WebhookSecretCipher,
)


def _fake_resolver(ip_str):
    family = socket.AF_INET6 if ":" in ip_str else socket.AF_INET

    def _resolve(host, port, **kwargs):
        return [(family, socket.SOCK_STREAM, 6, "", (ip_str, port))]

    return _resolve


class WebhookPolicyTests(SimpleTestCase):
    def test_label_and_event_types_validation(self):
        self.assertEqual(validate_label("  CRM Sync  "), "CRM Sync")
        for bad in ("", "   ", "a" * 81, "bad\x00label", 123):
            with self.assertRaises(ValueError):
                validate_label(bad)

        self.assertEqual(
            validate_event_types(["workspace.updated", "workspace.created"]),
            ["workspace.created", "workspace.updated"],
        )
        self.assertEqual(
            validate_event_types(["lead.updated", "lead.created"]),
            ["lead.created", "lead.updated"],
        )
        self.assertEqual(
            validate_event_types(
                [
                    "payment.refunded",
                    "payment.failed",
                    "payment.succeeded",
                    "payment.initiated",
                    "billing_record.voided",
                    "billing_record.issued",
                ]
            ),
            [
                "billing_record.issued",
                "billing_record.voided",
                "payment.failed",
                "payment.initiated",
                "payment.refunded",
                "payment.succeeded",
            ],
        )
        p11_events = [
            "menu.item_archived",
            "menu.item_created",
            "menu.item_published",
            "menu.item_unpublished",
            "menu.item_updated",
            "order.cancelled",
            "order.completed",
            "order.confirmed",
            "order.preparing",
            "order.ready",
            "order.submitted",
        ]
        self.assertEqual(validate_event_types(list(reversed(p11_events))), p11_events)
        p12_events = [
            "case.archived",
            "case.created",
            "case.status_changed",
            "case.updated",
            "case_document.access_granted",
            "case_document.access_revoked",
            "case_document.archived",
            "case_document.updated",
            "case_document.uploaded",
            "case_party.added",
            "case_party.removed",
            "case_party.updated",
            "case_task.cancelled",
            "case_task.completed",
            "case_task.created",
            "case_task.updated",
        ]
        self.assertEqual(validate_event_types(list(reversed(p12_events))), p12_events)
        for bad in ([], ["unknown.event"], ["workspace.created", "workspace.created"], "str"):
            with self.assertRaises(ValueError):
                validate_event_types(bad)

    def test_url_syntax_and_ssrf_blocklist(self):
        url, host, port = validate_url_syntax("https://hooks.example.com/events")
        self.assertEqual(
            (url, host, port), ("https://hooks.example.com/events", "hooks.example.com", 443)
        )

        for bad in (
            "http://hooks.example.com/events",
            "https://user:pass@hooks.example.com/events",
            "https://hooks.example.com/events#frag",
            "ftp://hooks.example.com/events",
            "https://hooks.example.com/has space",
            "",
        ):
            with self.assertRaises(ValueError):
                validate_url_syntax(bad)

        for blocked_ip in (
            "127.0.0.1",
            "10.0.0.1",
            "172.16.0.1",
            "192.168.1.1",
            "169.254.169.254",
            "0.0.0.0",  # noqa: S104
            "::1",
            "fc00::1",
            "fe80::1",
            "::ffff:127.0.0.1",
            "::ffff:169.254.169.254",
        ):
            self.assertTrue(is_forbidden_ip(ipaddress.ip_address(blocked_ip)), blocked_ip)
            validator = DestinationUrlValidator(
                resolver=_fake_resolver(blocked_ip), allow_loopback_http=False
            )
            with self.assertRaises(WebhookInvalid):
                validator.validate("https://hooks.example.com/modora")

        allowed_validator = DestinationUrlValidator(
            resolver=_fake_resolver("93.184.216.34"), allow_loopback_http=False
        )
        self.assertEqual(
            allowed_validator.validate("https://hooks.example.com/modora"),
            "https://hooks.example.com/modora",
        )

    def test_cipher_encrypt_decrypt_and_fail_closed(self):
        key = Fernet.generate_key().decode("ascii")
        cipher = WebhookSecretCipher(key=key)
        sample = "whsec_sample_plaintext_secret_value_for_unit_test"
        ct = cipher.encrypt(sample)
        self.assertNotIn(sample, ct)
        self.assertEqual(cipher.decrypt(ct), sample)
        self.assertEqual(secret_prefix(sample), "whsec_sample_p")

        with self.assertRaises(WebhookUnavailable):
            WebhookSecretCipher(key="").encrypt(sample)
