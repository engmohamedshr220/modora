from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from apps.booking.domain.free_busy import (
    MAX_GRANT_LIFETIME_DAYS,
    can_accept_grant,
    can_revoke_grant,
    is_grant_effective,
    validate_grant_create,
)


def _now():
    return datetime(2026, 12, 28, 10, 0, 0, tzinfo=UTC)


def test_validate_grant_create_valid_provider_and_resource():
    src = uuid4()
    tgt = uuid4()
    subj = uuid4()
    now = _now()
    expiry = (now + timedelta(days=30)).isoformat().replace("+00:00", "Z")

    normalized, errors = validate_grant_create(
        {
            "target_workspace_id": str(tgt),
            "subject_type": "provider",
            "subject_id": str(subj),
            "expires_at": expiry,
        },
        source_workspace_id=src,
        now=now,
    )
    assert errors == []
    assert normalized["target_workspace_id"] == tgt
    assert normalized["subject_type"] == "provider"
    assert normalized["subject_id"] == subj
    assert normalized["expires_at"] == now + timedelta(days=30)

    normalized_no_exp, errors_no_exp = validate_grant_create(
        {
            "target_workspace_id": str(tgt),
            "subject_type": "resource",
            "subject_id": str(subj),
        },
        source_workspace_id=src,
        now=now,
    )
    assert errors_no_exp == []
    assert normalized_no_exp["subject_type"] == "resource"
    assert normalized_no_exp["expires_at"] is None


def test_validate_grant_create_rejects_self_grant_unknown_keys_and_bad_subject():
    src = uuid4()
    now = _now()

    _, err_self = validate_grant_create(
        {
            "target_workspace_id": str(src),
            "subject_type": "provider",
            "subject_id": str(uuid4()),
        },
        source_workspace_id=src,
        now=now,
    )
    assert ("target_workspace_id", "invalid") in err_self

    _, err_extra = validate_grant_create(
        {
            "target_workspace_id": str(uuid4()),
            "subject_type": "provider",
            "subject_id": str(uuid4()),
            "extra": "nope",
        },
        source_workspace_id=src,
        now=now,
    )
    assert err_extra == [("body", "invalid")]

    _, err_type = validate_grant_create(
        {
            "target_workspace_id": str(uuid4()),
            "subject_type": "location",
            "subject_id": str(uuid4()),
        },
        source_workspace_id=src,
        now=now,
    )
    assert ("subject_type", "invalid") in err_type

    _, err_uuid = validate_grant_create(
        {
            "target_workspace_id": str(uuid4()).upper(),
            "subject_type": "provider",
            "subject_id": "bad",
        },
        source_workspace_id=src,
        now=now,
    )
    assert ("target_workspace_id", "invalid") in err_uuid
    assert ("subject_id", "invalid") in err_uuid


@pytest.mark.parametrize(
    "bad_expiry",
    [
        "2026-12-28T09:59:59Z",  # past
        "2026-12-28T10:00:00Z",  # equals now
        "2026-12-29T10:00:00",  # naive
        "not-a-timestamp",
    ],
)
def test_validate_grant_create_rejects_invalid_expires_at(bad_expiry):
    _, errors = validate_grant_create(
        {
            "target_workspace_id": str(uuid4()),
            "subject_type": "provider",
            "subject_id": str(uuid4()),
            "expires_at": bad_expiry,
        },
        source_workspace_id=uuid4(),
        now=_now(),
    )
    assert ("expires_at", "invalid") in errors


def test_validate_grant_create_rejects_expiry_over_max_lifetime():
    now = _now()
    too_far = (now + timedelta(days=MAX_GRANT_LIFETIME_DAYS, seconds=1)).isoformat()
    _, errors = validate_grant_create(
        {
            "target_workspace_id": str(uuid4()),
            "subject_type": "provider",
            "subject_id": str(uuid4()),
            "expires_at": too_far,
        },
        source_workspace_id=uuid4(),
        now=now,
    )
    assert ("expires_at", "invalid") in errors


def test_grant_state_predicates():
    now = _now()
    future = now + timedelta(hours=1)
    past = now - timedelta(seconds=1)

    assert is_grant_effective("active", None, now) is True
    assert is_grant_effective("active", future, now) is True
    assert is_grant_effective("active", past, now) is False
    assert is_grant_effective("active", now, now) is False
    assert is_grant_effective("pending", future, now) is False
    assert is_grant_effective("revoked", future, now) is False

    assert can_accept_grant("pending", None, now) is True
    assert can_accept_grant("pending", future, now) is True
    assert can_accept_grant("pending", past, now) is False
    assert can_accept_grant("active", future, now) is False
    assert can_accept_grant("revoked", future, now) is False

    assert can_revoke_grant("pending") is True
    assert can_revoke_grant("active") is True
    assert can_revoke_grant("revoked") is False
