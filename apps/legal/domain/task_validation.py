from datetime import UTC, datetime

from apps.legal.domain.case_validation import clean_text, parse_uuid_or_none
from apps.legal.domain.errors import InvalidLegalInput
from apps.legal.domain.transitions import TASK_PRIORITIES

MAX_TASK_TITLE_LENGTH = 200
MAX_TASK_DESCRIPTION_LENGTH = 4000

CREATE_TASK_FIELDS = frozenset(
    {"title", "description", "priority", "due_at", "assignee_account_id"}
)
PATCH_TASK_FIELDS = CREATE_TASK_FIELDS


def parse_utc_datetime_or_none(
    raw: object, field: str
) -> tuple[datetime | None, tuple[str, str] | None]:
    if raw is None:
        return None, None
    if not isinstance(raw, str) or not raw.strip():
        return None, (field, "invalid")
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None, (field, "invalid")
    if parsed.tzinfo is None:
        return None, (field, "invalid")
    return parsed.astimezone(UTC), None


def validate_task_create(raw_payload: object) -> dict:
    if not isinstance(raw_payload, dict):
        raise InvalidLegalInput([("body", "invalid")])
    errors: list[tuple[str, str]] = []
    if set(raw_payload) - CREATE_TASK_FIELDS:
        errors.append(("body", "invalid"))

    parsed: dict = {}
    if "title" not in raw_payload:
        errors.append(("title", "required"))
    else:
        val, err = clean_text(
            raw_payload["title"], "title", max_len=MAX_TASK_TITLE_LENGTH, required=True
        )
        if err:
            errors.append(err)
        else:
            parsed["title"] = val

    desc, err = clean_text(
        raw_payload.get("description", ""),
        "description",
        max_len=MAX_TASK_DESCRIPTION_LENGTH,
        required=False,
        allow_newlines=True,
    )
    if err:
        errors.append(err)
    else:
        parsed["description"] = desc

    priority = raw_payload.get("priority", "normal")
    if not isinstance(priority, str) or priority not in TASK_PRIORITIES:
        errors.append(("priority", "invalid"))
    else:
        parsed["priority"] = priority

    due_at, err = parse_utc_datetime_or_none(raw_payload.get("due_at"), "due_at")
    if err:
        errors.append(err)
    else:
        parsed["due_at"] = due_at

    assignee, err = parse_uuid_or_none(
        raw_payload.get("assignee_account_id"), "assignee_account_id"
    )
    if err:
        errors.append(err)
    else:
        parsed["assignee_account_id"] = assignee

    if errors:
        raise InvalidLegalInput(errors)
    return parsed


def validate_task_patch(raw_payload: object) -> dict:
    if not isinstance(raw_payload, dict) or not raw_payload:
        raise InvalidLegalInput([("body", "invalid")])
    errors: list[tuple[str, str]] = []
    if set(raw_payload) - PATCH_TASK_FIELDS:
        errors.append(("body", "invalid"))

    parsed: dict = {}
    if "title" in raw_payload:
        val, err = clean_text(
            raw_payload["title"], "title", max_len=MAX_TASK_TITLE_LENGTH, required=True
        )
        if err:
            errors.append(err)
        else:
            parsed["title"] = val

    if "description" in raw_payload:
        val, err = clean_text(
            raw_payload["description"],
            "description",
            max_len=MAX_TASK_DESCRIPTION_LENGTH,
            required=False,
            allow_newlines=True,
        )
        if err:
            errors.append(err)
        else:
            parsed["description"] = val

    if "priority" in raw_payload:
        priority = raw_payload["priority"]
        if not isinstance(priority, str) or priority not in TASK_PRIORITIES:
            errors.append(("priority", "invalid"))
        else:
            parsed["priority"] = priority

    if "due_at" in raw_payload:
        val, err = parse_utc_datetime_or_none(raw_payload["due_at"], "due_at")
        if err:
            errors.append(err)
        else:
            parsed["due_at"] = val

    if "assignee_account_id" in raw_payload:
        val, err = parse_uuid_or_none(raw_payload["assignee_account_id"], "assignee_account_id")
        if err:
            errors.append(err)
        else:
            parsed["assignee_account_id"] = val

    if errors:
        raise InvalidLegalInput(errors)
    return parsed
