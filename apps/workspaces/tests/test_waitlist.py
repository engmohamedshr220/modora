"""Unit and API contract tests for P5.04 offerings & opt-in waitlist."""

from __future__ import annotations

import pytest
from rest_framework.test import APIRequestFactory

from apps.workspaces.api.waitlist_views import PublicOfferingsView, PublicWaitlistView
from apps.workspaces.application.waitlist import (
    InMemoryWaitlistRepository,
    WaitlistService,
)
from apps.workspaces.domain.waitlist import (
    OFFERINGS,
    WaitlistValidationError,
    build_waitlist_fingerprint,
    normalize_email,
    validate_waitlist_submission,
)


class _DenyRateLimiter:
    def check_allowed(self, key: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
        return False, 42


def test_only_solo_appointments_is_available() -> None:
    available = [item.slug for item in OFFERINGS if item.status == "available"]
    assert available == ["solo_appointments"]
    for item in OFFERINGS:
        assert item.waitlist_enabled is (item.status == "coming_soon")


def test_normalize_email_lowercases_and_strips() -> None:
    assert normalize_email("  Alice.Example@Clinic.EG  ") == "alice.example@clinic.eg"


@pytest.mark.parametrize("bad_email", ["", "not-an-email", "a@b", None, 123])
def test_normalize_email_rejects_invalid(bad_email: object) -> None:
    with pytest.raises(WaitlistValidationError) as exc_info:
        normalize_email(bad_email)
    assert exc_info.value.code == "invalid_email"


def test_consent_true_required() -> None:
    for bad_consent in (False, None, "true", 1):
        with pytest.raises(WaitlistValidationError) as exc_info:
            validate_waitlist_submission(
                email="user@example.com",
                locale="en",
                offering_slug="team_scheduling",
                consent=bad_consent,
            )
        assert exc_info.value.code == "consent_required"


def test_available_offering_rejected_for_waitlist() -> None:
    with pytest.raises(WaitlistValidationError) as exc_info:
        validate_waitlist_submission(
            email="user@example.com",
            locale="ar",
            offering_slug="solo_appointments",
            consent=True,
        )
    assert exc_info.value.code == "offering_already_available"


def test_unknown_offering_rejected_for_waitlist() -> None:
    with pytest.raises(WaitlistValidationError) as exc_info:
        validate_waitlist_submission(
            email="user@example.com",
            locale="en",
            offering_slug="unknown_module",
            consent=True,
        )
    assert exc_info.value.code == "invalid_offering"


def test_fingerprint_is_deterministic_after_normalization() -> None:
    req = validate_waitlist_submission(
        email="  User@Example.com ",
        locale="ar",
        offering_slug="CRM",
        consent=True,
    )
    assert req.email == "user@example.com"
    assert req.locale == "ar"
    assert req.offering_slug == "crm"
    assert req.fingerprint == build_waitlist_fingerprint("user@example.com", "crm")


def test_get_public_offerings_contract() -> None:
    factory = APIRequestFactory()
    request = factory.get("/v1/public/offerings")
    response = PublicOfferingsView.as_view()(request)

    assert response.status_code == 200
    assert response["Modora-Request-Id"]
    offerings = response.data["offerings"]
    assert offerings[0]["slug"] == "solo_appointments"
    assert offerings[0]["status"] == "available"
    assert offerings[0]["waitlist_enabled"] is False


def test_post_waitlist_creates_and_deduplicates() -> None:
    service = WaitlistService(repository=InMemoryWaitlistRepository())
    view = PublicWaitlistView.as_view(service=service)
    factory = APIRequestFactory()

    payload = {
        "email": "Owner@Example.com",
        "locale": "en",
        "offering_slug": "team_scheduling",
        "consent": True,
    }
    first = view(factory.post("/v1/public/waitlist", payload, format="json"))
    second = view(factory.post("/v1/public/waitlist", payload, format="json"))

    assert first.status_code == 201
    assert first.data["already_registered"] is False
    assert first["Cache-Control"] == "no-store"
    assert first["Modora-Request-Id"]

    assert second.status_code == 200
    assert second.data["already_registered"] is True
    assert second["Cache-Control"] == "no-store"


def test_post_waitlist_rfc9457_errors_and_rate_limit() -> None:
    factory = APIRequestFactory()
    service = WaitlistService(repository=InMemoryWaitlistRepository())
    view = PublicWaitlistView.as_view(service=service)

    no_consent = view(
        factory.post(
            "/v1/public/waitlist",
            {"email": "a@example.com", "offering_slug": "crm", "consent": False},
            format="json",
        )
    )
    no_consent.render()
    assert no_consent.status_code == 400
    assert no_consent["Content-Type"].startswith("application/problem+json")
    assert no_consent.data["code"] == "consent_required"

    available = view(
        factory.post(
            "/v1/public/waitlist",
            {"email": "a@example.com", "offering_slug": "solo_appointments", "consent": True},
            format="json",
        )
    )
    assert available.status_code == 409
    assert available.data["code"] == "offering_already_available"

    limited_service = WaitlistService(
        repository=InMemoryWaitlistRepository(),
        rate_limiter=_DenyRateLimiter(),
    )
    limited = PublicWaitlistView.as_view(service=limited_service)(
        factory.post(
            "/v1/public/waitlist",
            {"email": "a@example.com", "offering_slug": "crm", "consent": True},
            format="json",
        )
    )
    assert limited.status_code == 429
    assert limited["Retry-After"] == "42"
    assert limited.data["code"] == "rate_limit_exceeded"
