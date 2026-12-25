import re
import unicodedata

LOCALES = ("ar", "en")
PATCHABLE_FIELDS = frozenset({"slug", "display_name", "headline", "bio"})
SLUG_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,62}[a-z0-9])$", re.ASCII)
ETAG_PATTERN = re.compile(r'^"v([1-9]\d*)"$', re.ASCII)

MAX_DISPLAY_NAME_LENGTH = 120
MAX_HEADLINE_LENGTH = 200
MAX_BIO_LENGTH = 2000


def format_etag(version: int) -> str:
    return f'"v{version}"'


def parse_etag(raw: str):
    if not isinstance(raw, str):
        raise ValueError("if_match")
    if raw == "*":
        return "*"
    match = ETAG_PATTERN.fullmatch(raw)
    if not match:
        raise ValueError("if_match")
    return int(match.group(1))


def validate_slug(raw) -> str:
    if not isinstance(raw, str):
        raise ValueError("invalid")
    if raw != raw.strip() or "--" in raw or not SLUG_PATTERN.fullmatch(raw):
        raise ValueError("invalid")
    return raw


def _has_disallowed_control_chars(value: str) -> bool:
    for ch in value:
        cat = unicodedata.category(ch)
        if cat in {"Cc", "Cf", "Cs"} and ch not in ("\n", "\r", "\t"):
            return True
    return False


def validate_bilingual_text(
    raw, *, required: bool, max_length: int, allow_newlines: bool = False
) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise ValueError("invalid")
    if set(raw) - set(LOCALES):
        raise ValueError("invalid")
    cleaned: dict[str, str] = {}
    for locale in LOCALES:
        if locale not in raw:
            continue
        val = raw[locale]
        if not isinstance(val, str):
            raise ValueError("invalid")
        normalized = unicodedata.normalize("NFC", val).strip()
        if not allow_newlines and any(ch in normalized for ch in ("\n", "\r")):
            raise ValueError("invalid")
        if _has_disallowed_control_chars(normalized):
            raise ValueError("invalid")
        if len(normalized) > max_length:
            raise ValueError("invalid_length")
        if normalized:
            cleaned[locale] = normalized
    if required and not cleaned:
        raise ValueError("required")
    return cleaned


def validate_profile_patch(data, *, creating: bool) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or not data or (set(data) - PATCHABLE_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    if creating:
        if "slug" not in data:
            errors.append(("slug", "required"))
        if "display_name" not in data:
            errors.append(("display_name", "required"))

    if "slug" in data:
        try:
            normalized["slug"] = validate_slug(data["slug"])
        except ValueError as err:
            errors.append(("slug", str(err)))

    if "display_name" in data:
        try:
            normalized["display_name"] = validate_bilingual_text(
                data["display_name"],
                required=True,
                max_length=MAX_DISPLAY_NAME_LENGTH,
            )
        except ValueError as err:
            errors.append(("display_name", str(err)))

    if "headline" in data:
        try:
            normalized["headline"] = validate_bilingual_text(
                data["headline"],
                required=False,
                max_length=MAX_HEADLINE_LENGTH,
            )
        except ValueError as err:
            errors.append(("headline", str(err)))

    if "bio" in data:
        try:
            normalized["bio"] = validate_bilingual_text(
                data["bio"],
                required=False,
                max_length=MAX_BIO_LENGTH,
                allow_newlines=True,
            )
        except ValueError as err:
            errors.append(("bio", str(err)))

    return normalized, errors
