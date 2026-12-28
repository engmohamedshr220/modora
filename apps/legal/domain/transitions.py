from apps.legal.domain.errors import (
    InvalidCaseTransition,
    InvalidDocumentTransition,
    InvalidTaskTransition,
)

CASE_STATUSES = ("open", "in_progress", "on_hold", "closed", "archived")
PARTY_ROLES = ("client", "opposing", "witness", "counsel", "other")

CASE_TRANSITIONS: dict[str, tuple[frozenset[str], str]] = {
    "start": (frozenset({"open", "on_hold"}), "in_progress"),
    "hold": (frozenset({"open", "in_progress"}), "on_hold"),
    "close": (frozenset({"open", "in_progress", "on_hold"}), "closed"),
    "reopen": (frozenset({"closed"}), "open"),
    "archive": (frozenset({"open", "in_progress", "on_hold", "closed"}), "archived"),
}

DOCUMENT_STATUSES = ("active", "archived")
DOCUMENT_VISIBILITIES = ("restricted", "case_team")
DOCUMENT_GRANT_PERMISSIONS = ("read", "manage")

TASK_STATUSES = ("todo", "in_progress", "completed", "cancelled")
TASK_PRIORITIES = ("low", "normal", "high", "urgent")
TASK_OPEN_STATUSES = ("todo", "in_progress")

TASK_TRANSITIONS: dict[str, tuple[frozenset[str], str]] = {
    "start": (frozenset({"todo"}), "in_progress"),
    "complete": (frozenset({"todo", "in_progress"}), "completed"),
    "cancel": (frozenset({"todo", "in_progress"}), "cancelled"),
}


def next_case_status(current: str, action: str) -> str:
    spec = CASE_TRANSITIONS.get(action)
    if spec is None:
        raise InvalidCaseTransition
    allowed_from, target = spec
    if current not in allowed_from:
        raise InvalidCaseTransition
    return target


def can_edit_case(status: str) -> bool:
    return status != "archived"


def next_document_status(current: str, action: str) -> str:
    if action != "archive" or current != "active":
        raise InvalidDocumentTransition
    return "archived"


def next_task_status(current: str, action: str) -> str:
    spec = TASK_TRANSITIONS.get(action)
    if spec is None:
        raise InvalidTaskTransition
    allowed_from, target = spec
    if current not in allowed_from:
        raise InvalidTaskTransition
    return target


def can_edit_task(status: str) -> bool:
    return status in TASK_OPEN_STATUSES
