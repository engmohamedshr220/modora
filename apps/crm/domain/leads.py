import re
import unicodedata

SOURCES = ("manual", "referral", "website", "social", "phone", "other")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_PATTERN = re.compile(r"^\+[1-9][0-9]{6,14}$", re.ASCII)
ETAG_PATTERN = re.compile(r'^"v([1-9][0-9]*)"$', re.ASCII)
CREATE_FIELDS = frozenset(
    {
        "full_name",
        "email",
        "phone",
        "source",
        "notes",
        "assignee_membership_id",
        "branch_id",
        "department_id",
    }
)
PATCH_FIELDS = CREATE_FIELDS - {"branch_id", "department_id"}


def _invalid(field):
    raise ValueError(field)


def _text(field, value, *, required, maximum, multiline=False):
    if value is None:
        if required:
            _invalid(field)
        return None
    if not isinstance(value, str):
        _invalid(field)
    normalized = unicodedata.normalize("NFC", value).strip()
    if not normalized or len(normalized) > maximum:
        _invalid(field)
    if not multiline and any(
        char in "\r\n" or unicodedata.category(char) in {"Zl", "Zp"} for char in normalized
    ):
        _invalid(field)
    if any(
        unicodedata.category(char) in {"Cf", "Cs"}
        or (unicodedata.category(char) == "Cc" and not (multiline and char in "\n\t"))
        for char in normalized
    ):
        _invalid(field)
    return normalized


def _contact(field, value, *, kind):
    result = _text(field, value, required=False, maximum=254 if kind == "email" else 32)
    if result is None:
        return None
    if kind == "email":
        if not EMAIL_PATTERN.fullmatch(result):
            _invalid(field)
    else:
        compact = re.sub(r"[\s.()-]", "", result)
        if not PHONE_PATTERN.fullmatch(compact):
            _invalid(field)
    return result


def _uuid_or_none(field, value):
    if value is None:
        return None
    from uuid import UUID

    try:
        result = UUID(value) if isinstance(value, str) else value
    except (ValueError, TypeError, AttributeError):
        _invalid(field)
    if not isinstance(result, UUID) or str(result) != str(value):
        _invalid(field)
    return result


def validate_create(raw, *, actor_scope):
    if not isinstance(raw, dict):
        _invalid("body")
    if set(raw) - CREATE_FIELDS:
        _invalid(sorted(set(raw) - CREATE_FIELDS)[0])
    full_name = _text("full_name", raw.get("full_name"), required=True, maximum=160)
    email = _contact("email", raw.get("email"), kind="email")
    phone = _contact("phone", raw.get("phone"), kind="phone")
    if email is None and phone is None:
        _invalid("email")
    source = raw.get("source", "manual")
    if source not in SOURCES:
        _invalid("source")
    notes = raw.get("notes")
    if notes is not None:
        notes = _text("notes", notes, required=False, maximum=2000, multiline=True)
    assignee = _uuid_or_none("assignee_membership_id", raw.get("assignee_membership_id"))

    explicit_scope = "branch_id" in raw or "department_id" in raw
    if explicit_scope:
        branch = _uuid_or_none("branch_id", raw.get("branch_id"))
        department = _uuid_or_none("department_id", raw.get("department_id"))
    else:
        branch = actor_scope.branch_id
        department = actor_scope.department_id
    if department is not None and branch is None:
        _invalid("department_id")
    if actor_scope.is_workspace_wide:
        allowed = True
    elif actor_scope.branch_id is None or actor_scope.branch_id != branch:
        allowed = False
    elif actor_scope.department_id is not None:
        allowed = department == actor_scope.department_id
    else:
        allowed = True
    if not allowed:
        _invalid("branch_id")
    return {
        "full_name": full_name,
        "email": email,
        "phone": phone,
        "source": source,
        "notes": notes,
        "assignee_membership_id": assignee,
        "branch_id": branch,
        "department_id": department,
    }


def validate_patch(raw, current):
    if not isinstance(raw, dict) or not raw:
        _invalid("body")
    if set(raw) - PATCH_FIELDS:
        _invalid(sorted(set(raw) - PATCH_FIELDS)[0])
    result = dict(current)
    for field, value in raw.items():
        if field == "full_name":
            result[field] = _text(field, value, required=True, maximum=160)
        elif field == "email":
            result[field] = _contact(field, value, kind="email")
        elif field == "phone":
            result[field] = _contact(field, value, kind="phone")
        elif field == "source":
            if value not in SOURCES:
                _invalid(field)
            result[field] = value
        elif field == "notes":
            result[field] = (
                None
                if value is None
                else _text(field, value, required=False, maximum=2000, multiline=True)
            )
        elif field == "assignee_membership_id":
            result[field] = _uuid_or_none(field, value)
    if result["email"] is None and result["phone"] is None:
        _invalid("email")
    return result


def format_etag(version):
    return f'"v{version}"'


def parse_etag(value):
    if not isinstance(value, str):
        raise ValueError("if_match")
    match = ETAG_PATTERN.fullmatch(value)
    if match is None:
        raise ValueError("if_match")
    return int(match.group(1))
