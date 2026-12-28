import re
import unicodedata

_ETAG = re.compile(r'^"v([1-9][0-9]*)"$', re.ASCII)


def normalize_title(value):
    if not isinstance(value, str):
        raise ValueError("title")
    normalized = unicodedata.normalize("NFC", value)
    if any(unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for c in normalized):
        raise ValueError("title")
    value = normalized.strip()
    if not 1 <= len(value) <= 160:
        raise ValueError("title")
    return value


def parse_etag(value):
    match = _ETAG.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError("if_match")
    return int(match.group(1))


def transition(current_kind, current_code, target_code, target_state):
    if current_code == target_code:
        return False
    if current_kind != "open" or target_state != "active":
        raise ValueError("invalid_state_transition")
    return True
