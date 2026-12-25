import http.client
import ipaddress
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from django.conf import settings

from apps.integrations.domain.webhooks import is_forbidden_ip, validate_url_syntax


@dataclass(frozen=True)
class DeliveryHttpResult:
    response_status: int | None
    error_code: str | None
    duration_ms: int


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, pinned_ip, port, server_hostname, timeout, context):
        super().__init__(host=pinned_ip, port=port, timeout=timeout, context=context)
        self._server_hostname = server_hostname

    def connect(self):
        raw_sock = socket.create_connection((self.host, self.port), self.timeout)
        self.sock = self._context.wrap_socket(raw_sock, server_hostname=self._server_hostname)


class PinnedHttpWebhookSender:
    def __init__(self, *, resolver=None, timeout=None, allow_loopback_http=None):
        self.resolver = resolver or socket.getaddrinfo
        self._timeout = timeout
        self._allow_loopback_http = allow_loopback_http

    def _timeout_seconds(self):
        if self._timeout is not None:
            return self._timeout
        return getattr(settings, "WEBHOOK_DELIVERY_TIMEOUT_SECONDS", 5)

    def _loopback_allowed(self):
        if self._allow_loopback_http is not None:
            return self._allow_loopback_http
        return bool(getattr(settings, "WEBHOOK_ALLOW_LOOPBACK_HTTP", False))

    def _resolve_pinned_ip(self, url):
        allow_loopback = self._loopback_allowed()
        try:
            clean_url, hostname, port = validate_url_syntax(url, allow_loopback_http=allow_loopback)
        except ValueError:
            return None, None, None, None

        parsed = urlsplit(clean_url)
        try:
            literal_ip = ipaddress.ip_address(hostname)
        except ValueError:
            literal_ip = None

        if literal_ip is not None:
            if is_forbidden_ip(literal_ip, allow_loopback_http=allow_loopback):
                return None, None, None, None
            return str(literal_ip), parsed, hostname, port

        try:
            infos = self.resolver(hostname, port, type=socket.SOCK_STREAM)
        except OSError:
            return None, None, None, None
        if not infos:
            return None, None, None, None

        pinned = None
        for _, _, _, _, sockaddr in infos:
            ip_obj = ipaddress.ip_address(sockaddr[0])
            if is_forbidden_ip(ip_obj, allow_loopback_http=allow_loopback):
                return None, None, None, None
            if pinned is None:
                pinned = str(ip_obj)
        return pinned, parsed, hostname, port

    def send(self, url, raw_body: bytes, headers: dict[str, str]) -> DeliveryHttpResult:
        started = time.monotonic()
        pinned_ip, parsed, hostname, port = self._resolve_pinned_ip(url)
        if pinned_ip is None:
            elapsed = int((time.monotonic() - started) * 1000)
            return DeliveryHttpResult(None, "ssrf_blocked", elapsed)

        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        req_headers = {
            **headers,
            "Host": parsed.netloc,
            "Content-Length": str(len(raw_body)),
            "Connection": "close",
        }
        timeout = self._timeout_seconds()
        conn = None
        try:
            if parsed.scheme == "https":
                context = ssl.create_default_context()
                conn = _PinnedHTTPSConnection(pinned_ip, port, hostname, timeout, context)
            else:
                conn = http.client.HTTPConnection(pinned_ip, port=port, timeout=timeout)
            conn.request("POST", path, body=raw_body, headers=req_headers)
            response = conn.getresponse()
            status = response.status
            response.close()
            elapsed = int((time.monotonic() - started) * 1000)
            if 200 <= status < 300:
                return DeliveryHttpResult(status, None, elapsed)
            if 300 <= status < 400:
                return DeliveryHttpResult(status, "redirect_not_allowed", elapsed)
            return DeliveryHttpResult(status, f"http_{status}", elapsed)
        except TimeoutError:
            elapsed = int((time.monotonic() - started) * 1000)
            return DeliveryHttpResult(None, "timeout", elapsed)
        except ssl.SSLError:
            elapsed = int((time.monotonic() - started) * 1000)
            return DeliveryHttpResult(None, "tls_error", elapsed)
        except (OSError, http.client.HTTPException):
            elapsed = int((time.monotonic() - started) * 1000)
            return DeliveryHttpResult(None, "connection_error", elapsed)
        finally:
            if conn is not None:
                conn.close()
