import posixpath
import re
import unicodedata
from urllib.parse import quote
from uuid import UUID

from apps.legal.domain.case_validation import clean_text, has_forbidden_controls
from apps.legal.domain.errors import InvalidLegalInput
from apps.legal.domain.transitions import DOCUMENT_GRANT_PERMISSIONS, DOCUMENT_VISIBILITIES

MAX_DOCUMENT_TITLE_LENGTH = 160
MAX_FILENAME_LENGTH = 180

_UUID_SEGMENT = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
STORAGE_KEY_PATTERN = re.compile(
    rf"^{_UUID_SEGMENT}/{_UUID_SEGMENT}/{_UUID_SEGMENT}\.(?:bin|enc)$",
    re.ASCII,
)

ALLOWED_EXTENSIONS_BY_MIME: dict[str, frozenset[str]] = {
    "application/pdf": frozenset({".pdf"}),
    "text/plain": frozenset({".txt"}),
    "image/png": frozenset({".png"}),
    "image/jpeg": frozenset({".jpg", ".jpeg"}),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": frozenset({".docx"}),
}

PATCH_DOCUMENT_FIELDS = frozenset({"title", "visibility"})
GRANT_DOCUMENT_FIELDS = frozenset({"account_id", "permission"})


def build_storage_key(workspace_id: UUID, case_id: UUID, file_id: UUID) -> str:
    key = f"{workspace_id}/{case_id}/{file_id}.enc"
    validate_storage_key(key)
    return key


def validate_storage_key(storage_key: str) -> str:
    if not isinstance(storage_key, str) or not STORAGE_KEY_PATTERN.fullmatch(storage_key):
        raise ValueError("Invalid document storage key.")
    return storage_key


def sanitize_filename(raw_name: object) -> str:
    if not isinstance(raw_name, str):
        raise InvalidLegalInput([("file", "invalid")])
    normalized = unicodedata.normalize("NFC", raw_name).strip()
    if not normalized or "\x00" in normalized:
        raise InvalidLegalInput([("file", "invalid")])
    # Strip Windows and POSIX directory components.
    base = normalized.replace("\\", "/").split("/")[-1].strip()
    if not base or base in (".", "..") or has_forbidden_controls(base):
        raise InvalidLegalInput([("file", "invalid")])
    cleaned = base.replace('"', "_").replace(";", "_")
    if len(cleaned) > MAX_FILENAME_LENGTH:
        stem, ext = posixpath.splitext(cleaned)
        if len(ext) >= MAX_FILENAME_LENGTH:
            raise InvalidLegalInput([("file", "invalid_length")])
        cleaned = stem[: MAX_FILENAME_LENGTH - len(ext)] + ext
    if not cleaned or cleaned in (".", ".."):
        raise InvalidLegalInput([("file", "invalid")])
    return cleaned


def validate_document_file_metadata(
    raw_filename: object, raw_content_type: object
) -> tuple[str, str]:
    filename = sanitize_filename(raw_filename)
    if not isinstance(raw_content_type, str):
        raise InvalidLegalInput([("file", "invalid")])
    content_type = raw_content_type.split(";", 1)[0].strip().lower()
    allowed_exts = ALLOWED_EXTENSIONS_BY_MIME.get(content_type)
    if not allowed_exts:
        raise InvalidLegalInput([("file", "invalid")])
    _, ext = posixpath.splitext(filename)
    if ext.lower() not in allowed_exts:
        raise InvalidLegalInput([("file", "invalid")])
    return filename, content_type


def build_content_disposition(filename: str) -> str:
    ascii_chars = []
    for ch in filename:
        code = ord(ch)
        if 0x20 <= code <= 0x7E and ch not in ('"', "\\", ";"):
            ascii_chars.append(ch)
        else:
            ascii_chars.append("_")
    ascii_fallback = "".join(ascii_chars).strip() or "document"
    encoded = quote(filename, safe="")
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded}"


def validate_document_upload_fields(raw_title: object, raw_visibility: object) -> tuple[str, str]:
    errors: list[tuple[str, str]] = []
    title, err = clean_text(raw_title, "title", max_len=MAX_DOCUMENT_TITLE_LENGTH, required=True)
    if err:
        errors.append(err)
    if raw_visibility is None or raw_visibility == "":
        visibility = "restricted"
    elif isinstance(raw_visibility, str) and raw_visibility in DOCUMENT_VISIBILITIES:
        visibility = raw_visibility
    else:
        errors.append(("visibility", "invalid"))
        visibility = "restricted"
    if errors or title is None:
        raise InvalidLegalInput(errors)
    return title, visibility


def validate_document_patch(raw_payload: object) -> dict:
    if not isinstance(raw_payload, dict) or not raw_payload:
        raise InvalidLegalInput([("body", "invalid")])
    errors: list[tuple[str, str]] = []
    if set(raw_payload) - PATCH_DOCUMENT_FIELDS:
        errors.append(("body", "invalid"))
    parsed: dict = {}
    if "title" in raw_payload:
        title, err = clean_text(
            raw_payload["title"], "title", max_len=MAX_DOCUMENT_TITLE_LENGTH, required=True
        )
        if err:
            errors.append(err)
        else:
            parsed["title"] = title
    if "visibility" in raw_payload:
        vis = raw_payload["visibility"]
        if not isinstance(vis, str) or vis not in DOCUMENT_VISIBILITIES:
            errors.append(("visibility", "invalid"))
        else:
            parsed["visibility"] = vis
    if errors:
        raise InvalidLegalInput(errors)
    return parsed


def validate_document_grant(raw_payload: object) -> tuple[UUID, str]:
    if not isinstance(raw_payload, dict):
        raise InvalidLegalInput([("body", "invalid")])
    errors: list[tuple[str, str]] = []
    if set(raw_payload) - GRANT_DOCUMENT_FIELDS:
        errors.append(("body", "invalid"))
    raw_account = raw_payload.get("account_id")
    account_id: UUID | None = None
    if raw_account is None:
        errors.append(("account_id", "required"))
    elif not isinstance(raw_account, str):
        errors.append(("account_id", "invalid"))
    else:
        try:
            parsed = UUID(raw_account)
            if str(parsed) != raw_account:
                raise ValueError
            account_id = parsed
        except ValueError:
            errors.append(("account_id", "invalid"))
    permission = raw_payload.get("permission")
    if permission is None:
        errors.append(("permission", "required"))
    elif not isinstance(permission, str) or permission not in DOCUMENT_GRANT_PERMISSIONS:
        errors.append(("permission", "invalid"))
    if errors or account_id is None:
        raise InvalidLegalInput(errors)
    return account_id, permission
