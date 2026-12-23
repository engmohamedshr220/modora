import unicodedata
from datetime import datetime

CODE_LIFETIME_SECONDS = 15 * 60
PASSWORD_MIN = 15
PASSWORD_MAX = 128


def canonical_address(address: str) -> tuple[str, str]:
    local, separator, domain = address.strip().rpartition("@")
    if not separator or not local or not local.isascii():
        raise ValueError("Invalid address")
    domain = domain.encode("idna").decode("ascii").lower()
    recipient = f"{local}@{domain}"
    if len(recipient.encode("ascii")) > 254:
        raise ValueError("Invalid address")
    return recipient, recipient.lower()


def normalize_password(password: str) -> str:
    return unicodedata.normalize("NFC", password)


def password_length_valid(password: str) -> bool:
    return PASSWORD_MIN <= len(password) <= PASSWORD_MAX


def verification_eligible(
    *, expires_at: datetime, consumed_at: datetime | None, now: datetime
) -> bool:
    return consumed_at is None and now < expires_at
