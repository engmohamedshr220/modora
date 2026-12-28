"""Pure domain rules for workspace branches, departments, and organizational role scoping."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from uuid import UUID

ORG_STATUSES = ("active", "archived")
CODE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$", re.ASCII)
ETAG_PATTERN = re.compile(r'^"v([1-9][0-9]*)"$', re.ASCII)
MAX_NAME_LENGTH = 120
_SUPPORTED_LOCALES = ("ar", "en")


@dataclass(frozen=True)
class ActorScope:
    membership_id: UUID | None
    role: str | None
    branch_id: UUID | None
    department_id: UUID | None
    is_workspace_wide: bool


WORKSPACE_WIDE_SCOPE = ActorScope(
    membership_id=None,
    role=None,
    branch_id=None,
    department_id=None,
    is_workspace_wide=True,
)


def _has_forbidden_chars(text: str) -> bool:
    for ch in text:
        cat = unicodedata.category(ch)
        if cat in {"Cc", "Cf", "Cs"}:
            return True
    return False


def validate_org_name(raw) -> dict[str, str]:
    if not isinstance(raw, dict) or not raw:
        raise ValueError("name")
    unknown = set(raw) - set(_SUPPORTED_LOCALES)
    if unknown:
        raise ValueError("name")
    cleaned: dict[str, str] = {}
    for locale, value in raw.items():
        if value is None:
            continue
        if not isinstance(value, str):
            raise ValueError("name")
        normalized = unicodedata.normalize("NFC", value).strip()
        if not normalized:
            continue
        if len(normalized) > MAX_NAME_LENGTH or _has_forbidden_chars(normalized):
            raise ValueError("name")
        cleaned[locale] = normalized
    if not cleaned:
        raise ValueError("name")
    return cleaned


def validate_org_code(raw) -> str:
    if not isinstance(raw, str):
        raise ValueError("code")
    normalized = raw.strip().lower()
    if not CODE_PATTERN.fullmatch(normalized):
        raise ValueError("code")
    return normalized


def validate_org_status_filter(raw) -> str | None:
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str) or raw not in ORG_STATUSES:
        raise ValueError("status")
    return raw


def validate_scope_hierarchy(branch_id: UUID | None, department_id: UUID | None) -> None:
    if department_id is not None and branch_id is None:
        raise ValueError("department_id")


def format_org_etag(version: int) -> str:
    return f'"v{version}"'


def parse_org_etag(raw: str) -> int:
    if not isinstance(raw, str):
        raise ValueError("if_match")
    match = ETAG_PATTERN.fullmatch(raw.strip())
    if not match:
        raise ValueError("if_match")
    return int(match.group(1))


def scope_allows_target(
    scope: ActorScope,
    *,
    branch_id: UUID | None,
    department_id: UUID | None,
) -> bool:
    if scope.is_workspace_wide:
        return True
    if scope.branch_id is None:
        return False
    if branch_id != scope.branch_id:
        return False
    if scope.department_id is not None:
        return department_id == scope.department_id
    return True


def scope_allows_branch(scope: ActorScope, branch_id: UUID) -> bool:
    if scope.is_workspace_wide:
        return True
    return scope.branch_id == branch_id


def scope_allows_department(
    scope: ActorScope,
    *,
    branch_id: UUID,
    department_id: UUID,
) -> bool:
    if scope.is_workspace_wide:
        return True
    if scope.branch_id != branch_id:
        return False
    if scope.department_id is not None:
        return scope.department_id == department_id
    return True
