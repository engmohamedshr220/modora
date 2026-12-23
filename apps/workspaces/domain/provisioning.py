import unicodedata
from dataclasses import dataclass

BIDI_MARKS = frozenset(
    chr(value) for value in (0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A))
)
CURRENCY = "EGP"
TIME_ZONE = "Africa/Cairo"


class InvalidWorkspace(ValueError):
    def __init__(self, field, code):
        self.field = field
        self.code = code


@dataclass(frozen=True)
class WorkspaceCommand:
    name: str
    default_locale: str


def validate_workspace(name: str, default_locale: str) -> WorkspaceCommand:
    name = unicodedata.normalize("NFC", name).strip()
    if not name:
        raise InvalidWorkspace("name", "required")
    if len(name) > 120:
        raise InvalidWorkspace("name", "invalid_length")
    if any(unicodedata.category(char) in {"Cc", "Cs"} or char in BIDI_MARKS for char in name):
        raise InvalidWorkspace("name", "invalid")
    if default_locale not in {"ar", "en"}:
        raise InvalidWorkspace("default_locale", "invalid")
    return WorkspaceCommand(name, default_locale)
