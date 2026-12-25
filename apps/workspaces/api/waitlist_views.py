"""Public API views for offerings availability and opt-in waitlist (P5.04).

Errors follow RFC 9457 (application/problem+json). Waitlist writes return
Cache-Control: no-store and all responses include Modora-Request-Id.
"""

from __future__ import annotations

import uuid
from typing import Any

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.identity.api.transport import source_address
from apps.workspaces.application.waitlist import (
    RateLimiterUnavailableError,
    RateLimitExceededError,
    WaitlistService,
    WaitlistValidationError,
    build_default_waitlist_service,
)

PROBLEM_JSON = "application/problem+json"
_DEFAULT_WAITLIST_SERVICE: WaitlistService | None = None


def _default_service() -> WaitlistService:
    global _DEFAULT_WAITLIST_SERVICE
    if _DEFAULT_WAITLIST_SERVICE is None:
        _DEFAULT_WAITLIST_SERVICE = build_default_waitlist_service()
    return _DEFAULT_WAITLIST_SERVICE


def _request_id(request: Request) -> str:
    incoming = request.headers.get("Modora-Request-Id") or request.headers.get("X-Request-Id")
    return incoming.strip() if incoming and incoming.strip() else str(uuid.uuid4())


def _problem_response(
    *,
    request_id: str,
    http_status: int,
    code: str,
    title: str,
    detail: str,
    extra_headers: dict[str, str] | None = None,
) -> Response:
    payload: dict[str, Any] = {
        "type": f"https://modora.example/problems/{code}",
        "title": title,
        "status": http_status,
        "detail": detail,
        "code": code,
        "request_id": request_id,
    }
    response = Response(payload, status=http_status, content_type=PROBLEM_JSON)
    response["Modora-Request-Id"] = request_id
    response["Cache-Control"] = "no-store"
    if extra_headers:
        for header, value in extra_headers.items():
            response[header] = value
    return response


def _client_key(request: Request) -> str:
    return str(source_address(request) or "anonymous")


class PublicOfferingsView(APIView):
    """GET /v1/public/offerings — bilingual availability labels."""

    permission_classes = [AllowAny]
    authentication_classes: list[type[Any]] = []
    service: WaitlistService | None = None

    def get(self, request: Request) -> Response:
        req_id = _request_id(request)
        active_service = self.service or _default_service()
        offerings = [
            {
                "slug": item.slug,
                "status": item.status,
                "waitlist_enabled": item.waitlist_enabled,
                "name_en": item.name_en,
                "name_ar": item.name_ar,
                "description_en": item.description_en,
                "description_ar": item.description_ar,
                "phase": item.phase,
            }
            for item in active_service.list_offerings()
        ]
        response = Response({"offerings": offerings}, status=status.HTTP_200_OK)
        response["Modora-Request-Id"] = req_id
        return response


class PublicWaitlistView(APIView):
    """POST /v1/public/waitlist — opt-in waitlist registration."""

    permission_classes = [AllowAny]
    authentication_classes: list[type[Any]] = []
    service: WaitlistService | None = None

    def post(self, request: Request) -> Response:
        req_id = _request_id(request)
        data = request.data if isinstance(request.data, dict) else {}
        active_service = self.service or _default_service()

        try:
            result = active_service.join_waitlist(
                email=data.get("email"),
                locale=data.get("locale", "en"),
                offering_slug=data.get("offering_slug"),
                consent=data.get("consent"),
                client_key=_client_key(request),
            )
        except RateLimiterUnavailableError as exc:
            return _problem_response(
                request_id=req_id,
                http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="service_unavailable",
                title="Service Unavailable",
                detail=str(exc),
            )
        except RateLimitExceededError as exc:
            return _problem_response(
                request_id=req_id,
                http_status=status.HTTP_429_TOO_MANY_REQUESTS,
                code="rate_limit_exceeded",
                title="Too Many Requests",
                detail=str(exc),
                extra_headers={"Retry-After": str(exc.retry_after_seconds)},
            )
        except WaitlistValidationError as exc:
            http_status = (
                status.HTTP_409_CONFLICT
                if exc.code == "offering_already_available"
                else status.HTTP_400_BAD_REQUEST
            )
            return _problem_response(
                request_id=req_id,
                http_status=http_status,
                code=exc.code,
                title="Waitlist Validation Failed",
                detail=exc.message,
            )

        response_status = (
            status.HTTP_200_OK if result.already_registered else status.HTTP_201_CREATED
        )
        response = Response(
            {
                "status": result.status,
                "offering_slug": result.offering_slug,
                "locale": result.locale,
                "already_registered": result.already_registered,
            },
            status=response_status,
        )
        response["Modora-Request-Id"] = req_id
        response["Cache-Control"] = "no-store"
        return response
