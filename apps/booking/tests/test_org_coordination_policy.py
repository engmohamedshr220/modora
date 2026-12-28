from datetime import UTC, datetime, timedelta
from uuid import uuid4

from apps.booking.domain.org_coordination import (
    can_cancel_waitlist,
    can_promote_waitlist,
    can_transfer_status,
    validate_transfer_body,
    validate_waitlist_create,
    validate_waitlist_promote,
)


def test_transfer_validation_and_status():
    provider, location, resource = (str(uuid4()) for _ in range(3))
    body = {
        "provider_id": provider,
        "location_id": location,
        "starts_at": "2030-01-01T10:00:00Z",
        "resource_ids": [resource],
    }
    parsed, errors = validate_transfer_body(body)
    assert not errors and str(parsed["provider_id"]) == provider
    assert validate_transfer_body({**body, "resource_ids": [resource, resource]})[1]
    assert validate_transfer_body({**body, "starts_at": "2030-01-01T10:00:00"})[1]
    now = datetime.now(UTC)
    assert can_transfer_status("confirmed", None, now)
    assert can_transfer_status("requested", now + timedelta(seconds=1), now)
    assert not can_transfer_status("requested", now, now)
    assert not can_transfer_status("cancelled", None, now)


def test_waitlist_validation_and_transitions():
    body = {
        "customer_id": str(uuid4()),
        "service_id": str(uuid4()),
        "location_id": str(uuid4()),
        "preferred_start": "2030-01-01T10:00:00Z",
        "preferred_end": "2030-01-31T10:00:00Z",
    }
    result, errors = validate_waitlist_create(body)
    assert not errors and result["priority"] == "normal"
    assert validate_waitlist_create({**body, "preferred_end": "2030-02-01T10:00:00Z"})[1]
    assert validate_waitlist_create({**body, "extra": True})[1]
    assert not validate_waitlist_promote(
        {"provider_id": str(uuid4()), "starts_at": "2030-01-02T10:00:00Z"}
    )[1]
    assert can_promote_waitlist("waiting") and can_cancel_waitlist("waiting")
    assert not can_promote_waitlist("promoted") and not can_cancel_waitlist("cancelled")
