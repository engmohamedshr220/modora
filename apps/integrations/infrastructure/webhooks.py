import ipaddress
import secrets
import socket

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

from apps.integrations.application.webhook_types import (
    WebhookAdmission,
    WebhookInvalid,
    WebhookUnavailable,
)
from apps.integrations.domain.webhooks import is_forbidden_ip, validate_url_syntax
from modora.api.pagination import SignedCursorCodec
from modora.redis_admission import RateLimitUnavailable, SharedRateLimiter


class WebhookSecretTokens:
    def create(self):
        return "whsec_" + secrets.token_urlsafe(32)


class WebhookSecretCipher:
    def __init__(self, key=None):
        self._key = key

    def _fernet(self):
        raw = self._key if self._key is not None else settings.WEBHOOK_SIGNING_SECRET_KEY
        if not raw:
            raise WebhookUnavailable("Missing webhook signing secret encryption key.")
        try:
            return Fernet(raw.encode("ascii") if isinstance(raw, str) else raw)
        except (ValueError, TypeError) as error:
            raise WebhookUnavailable("Invalid webhook signing secret encryption key.") from error

    def encrypt(self, plaintext):
        return self._fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext):
        try:
            return self._fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError, TypeError) as error:
            raise WebhookUnavailable("Unable to decrypt webhook signing secret.") from error


class DestinationUrlValidator:
    def __init__(self, *, resolver=None, allow_loopback_http=None):
        self.resolver = resolver or socket.getaddrinfo
        self._allow_loopback_http = allow_loopback_http

    def _loopback_allowed(self):
        if self._allow_loopback_http is not None:
            return self._allow_loopback_http
        return bool(getattr(settings, "WEBHOOK_ALLOW_LOOPBACK_HTTP", False))

    def validate(self, raw_url):
        allow_loopback = self._loopback_allowed()
        try:
            url, hostname, port = validate_url_syntax(raw_url, allow_loopback_http=allow_loopback)
        except ValueError as error:
            raise WebhookInvalid("url") from error

        try:
            literal_ip = ipaddress.ip_address(hostname)
        except ValueError:
            literal_ip = None

        if literal_ip is not None:
            if is_forbidden_ip(literal_ip, allow_loopback_http=allow_loopback):
                raise WebhookInvalid("url")
            return url

        try:
            infos = self.resolver(hostname, port, type=socket.SOCK_STREAM)
        except OSError as error:
            raise WebhookInvalid("url") from error

        if not infos:
            raise WebhookInvalid("url")

        for _, _, _, _, sockaddr in infos:
            ip_obj = ipaddress.ip_address(sockaddr[0])
            if is_forbidden_ip(ip_obj, allow_loopback_http=allow_loopback):
                raise WebhookInvalid("url")
        return url


class WebhookRateLimits:
    def __init__(self, url):
        self.limiter = SharedRateLimiter(
            url, "modora:integrations:webhooks:v1", "integrations.webhooks.limit"
        )
        self.client = self.limiter.client

    def admit(self, group, **identifiers):
        budgets = [
            (scope, str(identifiers[scope]), limit, seconds)
            for scope, limit, seconds in settings.WEBHOOK_LIMITS[group]
        ]
        try:
            decision = self.limiter.admit(group, budgets)
        except RateLimitUnavailable as error:
            raise WebhookUnavailable from error
        return WebhookAdmission(decision.allowed, decision.retry_after)


class WebhookCursors(SignedCursorCodec):
    def __init__(self):
        super().__init__(salt="modora.webhook_endpoints.cursor.v1")
