from uuid import uuid4

import pytest

from apps.catalog.domain.providers import (
    validate_department_assignment_create,
    validate_department_assignment_patch,
)


def test_validate_department_assignment_create_valid_defaults_primary_false():
    provider_id = str(uuid4())
    branch_id = str(uuid4())
    department_id = str(uuid4())

    normalized, errors = validate_department_assignment_create(
        {
            "provider_id": provider_id,
            "branch_id": branch_id,
            "department_id": department_id,
        }
    )

    assert errors == []
    assert str(normalized["provider_id"]) == provider_id
    assert str(normalized["branch_id"]) == branch_id
    assert str(normalized["department_id"]) == department_id
    assert normalized["is_primary"] is False


def test_validate_department_assignment_create_valid_primary_true():
    provider_id = str(uuid4())
    branch_id = str(uuid4())
    department_id = str(uuid4())

    normalized, errors = validate_department_assignment_create(
        {
            "provider_id": provider_id,
            "branch_id": branch_id,
            "department_id": department_id,
            "is_primary": True,
        }
    )

    assert errors == []
    assert normalized["is_primary"] is True


@pytest.mark.parametrize(
    ("missing_field"),
    ["provider_id", "branch_id", "department_id"],
)
def test_validate_department_assignment_create_missing_required_uuid(missing_field):
    payload = {
        "provider_id": str(uuid4()),
        "branch_id": str(uuid4()),
        "department_id": str(uuid4()),
    }
    del payload[missing_field]

    _, errors = validate_department_assignment_create(payload)
    assert (missing_field, "required") in errors


def test_validate_department_assignment_create_rejects_non_canonical_uuid():
    raw_uuid = str(uuid4()).upper()
    _, errors = validate_department_assignment_create(
        {
            "provider_id": raw_uuid,
            "branch_id": "not-a-uuid",
            "department_id": 123,
        }
    )

    assert errors == [
        ("provider_id", "invalid"),
        ("branch_id", "invalid"),
        ("department_id", "invalid"),
    ]


def test_validate_department_assignment_create_rejects_unknown_fields_and_non_dict():
    _, errors = validate_department_assignment_create(
        {
            "provider_id": str(uuid4()),
            "branch_id": str(uuid4()),
            "department_id": str(uuid4()),
            "extra": True,
        }
    )
    assert errors == [("body", "invalid")]

    _, errors_non_dict = validate_department_assignment_create(["bad"])
    assert errors_non_dict == [("body", "invalid")]


@pytest.mark.parametrize("bad_value", ["true", 1, 0, None, {}])
def test_validate_department_assignment_create_rejects_non_bool_primary(bad_value):
    _, errors = validate_department_assignment_create(
        {
            "provider_id": str(uuid4()),
            "branch_id": str(uuid4()),
            "department_id": str(uuid4()),
            "is_primary": bad_value,
        }
    )
    assert errors == [("is_primary", "invalid")]


def test_validate_department_assignment_patch_valid():
    for value in (True, False):
        normalized, errors = validate_department_assignment_patch({"is_primary": value})
        assert errors == []
        assert normalized == {"is_primary": value}


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"is_primary": True, "branch_id": str(uuid4())},
        {"unknown": 1},
        "not-a-dict",
    ],
)
def test_validate_department_assignment_patch_rejects_empty_or_unknown(payload):
    _, errors = validate_department_assignment_patch(payload)
    assert errors == [("body", "invalid")]


@pytest.mark.parametrize("bad_value", ["false", 1, None, []])
def test_validate_department_assignment_patch_rejects_non_bool_primary(bad_value):
    _, errors = validate_department_assignment_patch({"is_primary": bad_value})
    assert errors == [("is_primary", "invalid")]
